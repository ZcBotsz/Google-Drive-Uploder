import pytest
from driveup.db import repo
from driveup.tests.test_worker import env, make_job, wait_done  # noqa: F401
from driveup.drive.errors import DriveError

@pytest.mark.asyncio
async def test_upload_protected_for_writers_and_readers(env):
    job_id = await make_job(env, [('secret.bin', b'abc' * 100)])
    await repo.update_job(env['db'], job_id, status='queued')
    env['worker'].spawn(job_id)
    await wait_done(env['worker'], job_id, env['db'])
    item = (await repo.items_of(env['db'], job_id))[0]
    assert item['state'] == 'done'
    assert item['drive']['protected'] is True
    restrictions = env['fd'].files[item['drive']['file_id']]['downloadRestrictions']['itemDownloadRestriction']
    assert restrictions == {'restrictedForReaders': True, 'restrictedForWriters': True}

@pytest.mark.asyncio
async def test_failed_protection_keeps_uploaded_id_for_retry(env):
    env['fd'].faults['protect'] = True
    job_id = await make_job(env, [('secret.bin', b'abc' * 100)])
    await repo.update_job(env['db'], job_id, status='queued')
    env['worker'].spawn(job_id)
    await wait_done(env['worker'], job_id, env['db'])
    item = (await repo.items_of(env['db'], job_id))[0]
    assert item['state'] == 'failed'
    assert item['drive']['protection_pending']
    fid = item['drive']['file_id']
    assert fid in env['fd'].uploaded
    env['fd'].faults['protect'] = False
    job = await repo.get_job(env['db'], job_id)
    await env['worker']._protect_uploaded(job, item, item['drive'])
    assert env['fd'].files[fid]['downloadRestrictions']['itemDownloadRestriction']['restrictedForWriters']
    assert len(env['fd'].uploaded) == 1

@pytest.mark.asyncio
async def test_recursive_inventory_skips_shortcuts_and_checks_limit(env):
    client = await env['accounts'].client(env['uid'])
    root = await client.create_folder('Root')
    sub = await client.create_folder('Nested', root['id'])
    for fid, mime, parent in [('f1', 'text/plain', root['id']), ('f2', 'text/plain', sub['id']), ('shortcut', 'application/vnd.google-apps.shortcut', root['id'])]:
        env['fd'].files[fid] = {'id': fid, 'name': fid, 'mimeType': mime, 'parents': [parent]}
    files = await client.protection_inventory(root['id'])
    assert {f['id'] for f in files} == {'f1', 'f2'}
    assert not [c for c in env['fd'].calls if c[0] == 'protect']
    with pytest.raises(DriveError):
        await client.protection_inventory(root['id'], max_items=1)
    assert not [c for c in env['fd'].calls if c[0] == 'protect']

@pytest.mark.asyncio
async def test_copy_preserves_original_name(env):
    client = await env['accounts'].client(env['uid'])
    env['fd'].files['src'] = {'id': 'src', 'name': 'video.mp4', 'mimeType': 'video/mp4', 'parents': ['root']}
    result = await client.copy_file('src')
    assert result['name'] == 'video.mp4'

@pytest.mark.asyncio
async def test_retry_preserves_completed_upload(env):
    env['fd'].faults['protect'] = True
    jid = await make_job(env, [('a.bin', b'hello' * 100)])
    await repo.update_job(env['db'], jid, status='queued')
    env['worker'].spawn(jid)
    await wait_done(env['worker'], jid, env['db'])
    item = (await repo.items_of(env['db'], jid))[0]
    fid = item['drive']['file_id']
    assert item['state'] == 'failed'
    env['fd'].faults['protect'] = False
    assert await repo.retry_failed(env['db'], jid) == 1
    item = (await repo.items_of(env['db'], jid))[0]
    assert item['drive']['file_id'] == fid and item['drive']['protection_pending']
    await repo.update_job(env['db'], jid, status='queued')
    env['worker'].spawn(jid)
    await wait_done(env['worker'], jid, env['db'])
    item = (await repo.items_of(env['db'], jid))[0]
    assert item['state'] == 'done' and item['drive']['file_id'] == fid
    assert len(env['fd'].uploaded) == 1

@pytest.mark.asyncio
async def test_concurrent_user_registration_is_atomic(env):
    import asyncio
    await asyncio.gather(*(repo.upsert_user(env['db'], 884422, name='same') for _ in range(40)))
    assert await env['db'].scalar('SELECT COUNT(*) FROM users WHERE user_id=?', (884422,)) == 1
    row = await env['db'].one("SELECT new_users FROM daily_stats WHERE day=date('now','localtime')")
    assert row['new_users'] == 2  # one fixture user, one new user

@pytest.mark.asyncio
async def test_floodwait_is_nonblocking_and_gates_future_edits():
    import asyncio
    from driveup.tg.ratelimit import FloodGate, safe_edit
    class Retry(Exception):
        retry_after = 1000
    class Bot:
        n = 0
        async def edit_message_text(self, **kw):
            self.n += 1
            raise Retry()
    bot = Bot()
    gate = FloodGate(min_gap=0)
    assert not await asyncio.wait_for(safe_edit(bot, 1, 2, 'a', gate=gate), timeout=1)
    assert gate.blocked(1)
    assert not await safe_edit(bot, 1, 2, 'b', gate=gate, force=True)
    assert bot.n == 1

@pytest.mark.asyncio
async def test_protection_diagnostics_reads_exact_file(env):
    client = await env['accounts'].client(env['uid'])
    env['fd'].files['file123456789'] = {'id':'file123456789','name':'sample', 'mimeType':'text/plain', 'parents':['root'], 'ownedByMe':True, 'capabilities': {'canChangeItemDownloadRestriction': True}}
    result = await client.protection_diagnostics('file123456789')
    assert result['ownedByMe'] and result['capabilities']['canChangeItemDownloadRestriction']
    assert not [x for x in env['fd'].calls if x[0] == 'protect']
