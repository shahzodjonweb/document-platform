"""Release transactions operate on real archives and a bounded fake Docker boundary."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

DIRECTORY = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('deployment_server', DIRECTORY / 'server.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

def saved_image(image, marker, oci=False):
    config=json.dumps({'architecture':'amd64','os':'linux','config':{'Labels':{'release':marker}},
                       'rootfs':{'type':'layers','diff_ids':['sha256:'+'a'*64]}}).encode()
    digest=hashlib.sha256(config).hexdigest()
    name='blobs/sha256/'+digest if oci else digest+'.json'
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode='w') as archive:
        for path,data in [(name,config),('manifest.json',json.dumps([{'Config':name,'RepoTags':[image],'Layers':[]}]).encode())]:
            item=tarfile.TarInfo(path);item.size=len(data);archive.addfile(item,io.BytesIO(data))
    return stream.getvalue(),'sha256:'+digest

class Docker:
    def __init__(self):
        # `images` is what the daemon holds; `loadable` is what a bundle would
        # add once `docker load` runs, so a reclaim before unpacking sees the
        # same thing it would on a real server.
        self.calls=[]; self.images={}; self.loadable={}; self.exports={}
        self.fail_health=False; self.project_exists=False
        # The services each release's stack defines, by a part of its release
        # id; any other release has them all. A running reader's container.
        self.stacks={}; self.reader=''; self.editor=''; self.ai_worker=''
    def services(self,args):
        config=args[args.index('-f')+1]
        named=[services for part,services in self.stacks.items() if part in config]
        return named[0] if named else ['db','redis','init','api','worker','ai-worker','batches','reader','editor','cleanup','bot','gateway']
    def __call__(self,args,**kwargs):
        self.calls.append(args)
        if args[:3]==['docker','compose','version']:return '2.39.0'
        if args[:2]==['docker','info']:return 'x86_64'
        if args[:2]==['docker','ps'] and 'label=com.docker.compose.service=reader' in args:return self.reader
        if args[:2]==['docker','ps'] and 'label=com.docker.compose.service=editor' in args:return self.editor
        if args[:2]==['docker','ps'] and 'label=com.docker.compose.service=ai-worker' in args:return self.ai_worker
        if args[:2]==['docker','ps']:return 'unmanaged-container' if self.project_exists else ''
        if args[:2]==['docker','compose'] and args[-2:]==['config','--services']:return '\n'.join(self.services(args))
        if args[:3]==['docker','volume','ls']:return ''
        if args[:2]==['docker','load']:
            self.images.update(self.loadable);self.loadable={};return ''
        if args[:2]==['docker','images']:
            prefix=args[args.index('--filter')+1].split('=',1)[1].rstrip('*')
            return '\n'.join(sorted(t for t in self.images if t.startswith(prefix)))
        if args[:3]==['docker','image','rm']:
            self.images.pop(args[-1],None);return ''
        if args[:3]==['docker','image','inspect']:return self.images[args[-1]]
        if args[:3]==['docker','image','save']:
            kwargs['output_stream'].write(self.exports[args[-1]]);return ''
        if 'pg_dump' in args:
            kwargs['output_stream'].write(b'PGDMP test backup');return ''
        if self.fail_health and 'up' in args and 'gateway' in args:
            self.fail_health=False
            raise server.DeploymentError('Synthetic failed health check')
        return ''

class Releases(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)/'docmaster'
        self.docker=Docker()
        for component in ('platform','web'):
            root=self.root/component;root.mkdir(parents=True)
            domain='api.docmaster.live' if component=='platform' else 'docmaster.live'
            env=root/'.env'
            env.write_text('\n'.join([
                'PUBLIC_DOMAIN='+domain, 'SECRET_KEY='+'s'*48, 'POSTGRES_PASSWORD='+'p'*40,
                'FILE_SECRET_KEY='+'f'*44, 'INTEGRATION_ENCRYPTION_KEY='+'i'*44,
                'ALLOWED_HOSTS=api.docmaster.live,127.0.0.1,localhost,api',
                'CSRF_TRUSTED_ORIGINS=https://docmaster.live',
                'DEBUG=0','DEVELOPMENT_LOGIN_ENABLED=0','COMMERCE_SANDBOX_ENABLED=0',
            ])+'\n');env.chmod(0o600)
    def tearDown(self):self.temp.cleanup()
    def deployer(self,component):return server.Deployer(self.root/component,component,self.docker)
    def bundle(self,component,run,*,contract='c'*64,architecture='amd64',attempt=1,corrupt=False):
        sha=hashlib.sha1((component+str(run)).encode()).hexdigest()
        release_id=f'{sha}-{run}-{attempt}'
        image=f'docmaster-{component}:{release_id}'
        image_bytes,config_id=saved_image(image,release_id)
        meta={'protocol':2,'component':component,'commit':sha,'release_id':release_id,
              'run_id':run,'run_attempt':attempt,'image':f'docmaster-{component}:{release_id}',
              'image_id':config_id,
              'architecture':architecture,'contract_sha256':contract,
              'archive_sha256':hashlib.sha256(image_bytes if not corrupt else b'wrong').hexdigest()}
        self.docker.loadable[meta['image']]=meta['image_id']
        self.docker.exports[meta['image']]=image_bytes
        members={'release.json':json.dumps(meta).encode(),'image.tar.gz':image_bytes,
                 'stack/compose.yaml':('name: docmaster-'+component+'\n').encode(),'stack/nginx.conf':b'server {}'}
        target=Path(self.temp.name)/(release_id+'.tgz')
        with tarfile.open(target,'w:gz') as archive:
            for name,data in members.items():
                info=tarfile.TarInfo(name);info.size=len(data);archive.addfile(info,io.BytesIO(data))
        return target,meta
    def deploy(self,component,run,**kwargs):
        bundle,meta=self.bundle(component,run,**kwargs)
        return self.deployer(component).deploy(bundle),meta
    def state(self,component):return json.loads((self.root/component/'state.json').read_text())
    def assert_only_project(self,component):
        for call in self.docker.calls:
            if '--project-name' in call:
                self.assertEqual(call[call.index('--project-name')+1],'docmaster-'+component)
                self.assertIn(str((self.root/component/'.env').resolve()),call)
        self.assertFalse(any('down' in c or 'prune' in c or '--remove-orphans' in c for c in self.docker.calls))

    def test_each_step_is_announced_and_housekeeping_cannot_hold_a_release(self):
        # 2026-12-15: two deployments sat silent until the job's 30-minute limit. Every step now
        # says itself on stderr, and housekeeping's Docker calls give up after RECLAIM_TIMEOUT.
        timeouts=[]
        def recording(args,**kwargs):
            if args[:2]==['docker','images'] or args[:3]==['docker','image','rm']:timeouts.append(kwargs.get('timeout'))
            return self.docker(args,**kwargs)
        self.deploy('platform',10);self.deploy('platform',11)
        bundle,meta=self.bundle('platform',12)
        said=io.StringIO()
        with contextlib.redirect_stderr(said):
            result=server.Deployer(self.root/'platform','platform',recording).deploy(bundle)
        self.assertEqual(result['status'],'deployed')
        steps=[line.split(' ',2)[2] for line in said.getvalue().splitlines() if line.startswith('DEPLOY +')]
        for step in ('removing superseded releases','unpacking the release','loading the image',
                     'migrations and static files (init)','rolling worker and batches','active; removing what it displaced'):
            self.assertIn(step,steps)
        self.assertLess(steps.index('loading the image'),steps.index('migrations and static files (init)'))
        self.assertTrue(timeouts and all(t==server.RECLAIM_TIMEOUT for t in timeouts),timeouts)
        # Labels only: no command line, path or setting reaches the log.
        for leak in ('--project-name','--env-file','pg_dump',str(self.root),'.env'):
            self.assertNotIn(leak,said.getvalue())

    def test_a_release_is_finished_or_undone_when_nobody_is_left_to_hear_it(self):
        # The connection that started the deployment can drop at any step. Saying the next step
        # then fails, which must neither stop the release nor the return to the previous one.
        class Gone(io.StringIO):
            def write(self,text):raise BrokenPipeError
        self.deploy('platform',10);before=self.state('platform')['active']
        self.docker.fail_health=True
        with contextlib.redirect_stderr(Gone()),self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        self.assertEqual((self.state('platform')['active'],self.state('platform')['pending']),(before,None))
        with contextlib.redirect_stderr(Gone()):
            result,meta=self.deploy('platform',12)
        self.assertEqual((result['status'],self.state('platform')['active']),('deployed',meta))

    def test_platform_first_release_starts_independently_and_backs_up(self):
        result,meta=self.deploy('platform',10)
        self.assertEqual(result['status'],'deployed')
        self.assertEqual(self.state('platform')['active'],meta)
        self.assertFalse((self.root/'web/state.json').exists())
        backups=list((self.root/'platform/backups').glob('*.dump'))
        self.assertEqual(backups[0].read_bytes(),b'PGDMP test backup')
        self.assertEqual(backups[0].stat().st_mode&0o777,0o600)
        self.assert_only_project('platform')

    def test_web_first_release_needs_no_platform_or_database(self):
        result,meta=self.deploy('web',2)
        self.assertEqual(result['status'],'deployed')
        self.assertFalse((self.root/'platform/state.json').exists())
        self.assert_only_project('web')
        self.assertFalse(any(x in c for c in self.docker.calls for x in ('db','redis','pg_dump','init','api','bot','worker','reader','editor')))

    def test_web_update_never_reads_or_changes_platform_state(self):
        self.deploy('platform',10);self.deploy('web',11)
        state=(self.root/'platform/state.json').read_bytes()
        # Removing peer state proves it is not an input to web deployment.
        (self.root/'platform/state.json').unlink()
        self.docker.calls.clear()
        self.assertEqual(self.deploy('web',12,contract='d'*64)[0]['status'],'deployed')
        self.assert_only_project('web')
        self.assertFalse((self.root/'platform/state.json').exists())
        (self.root/'platform/state.json').write_bytes(state)

    def test_platform_update_leaves_web_release_untouched(self):
        self.deploy('platform',10);self.deploy('web',11)
        active=self.state('web')
        self.docker.calls.clear();self.deploy('platform',12)
        self.assertEqual(self.state('web'),active)
        self.assert_only_project('platform')

    def test_failed_web_release_restores_only_web_without_database_commands(self):
        self.deploy('platform',10);self.deploy('web',11)
        platform=self.state('platform');web=self.state('web')['active']
        self.docker.calls.clear();self.docker.fail_health=True
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('web',12)
        self.assertEqual(self.state('platform'),platform)
        self.assertEqual(self.state('web')['active'],web)
        self.assertIsNone(self.state('web')['pending'])
        self.assert_only_project('web')
        self.assertFalse(any('pg_restore' in c or 'init' in c for c in self.docker.calls))

    def test_manual_rollback_affects_only_selected_project(self):
        self.deploy('platform',10);self.deploy('web',11)
        previous=self.state('platform')['active'];web=self.state('web')
        self.deploy('platform',12);self.docker.calls.clear()
        self.assertEqual(self.deployer('platform').rollback()['status'],'rolled_back')
        self.assertEqual(self.state('platform')['active'],previous)
        self.assertEqual(self.state('web'),web)
        self.assert_only_project('platform')

    def test_gateway_restarts_after_own_app_and_checks_routes(self):
        self.deploy('web',10)
        app=next(i for i,c in enumerate(self.docker.calls) if 'up' in c and 'web' in c)
        gateway=next(i for i,c in enumerate(self.docker.calls) if 'up' in c and 'gateway' in c)
        self.assertLess(app,gateway)
        self.assertIn('--force-recreate',self.docker.calls[gateway])
        self.assertTrue(any('http://127.0.0.1:8080/en/app' in c for c in self.docker.calls))

    def test_job_runners_roll_after_the_site_and_a_restore_does_not_wait_for_them(self):
        # A runner finishes its job before stopping; in the API's command that
        # drain would keep every replacement from starting.
        self.deploy('platform',10)
        ups=[c for c in self.docker.calls if 'up' in c]
        site=next(i for i,c in enumerate(ups) if 'api' in c)
        gateway=next(i for i,c in enumerate(ups) if 'gateway' in c)
        runners=next(i for i,c in enumerate(ups) if 'worker' in c)
        self.assertLess(site,gateway);self.assertLess(gateway,runners)
        self.assertNotIn('worker',ups[site]);self.assertNotIn('batches',ups[site])
        self.assertIn('batches',ups[runners]);self.assertNotIn('--timeout',ups[runners])
        self.docker.calls.clear();self.docker.fail_health=True
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=[c for c in self.docker.calls if 'up' in c and 'worker' in c][-1]
        self.assertEqual(restored[restored.index('--timeout')+1],'30')

    def test_the_cv_reader_rolls_on_its_own_after_the_site_and_before_the_job_runners(self):
        # Beside the worker it would wait out a deck's drain with CV files unread.
        self.deploy('platform',10)
        ups=[c for c in self.docker.calls if 'up' in c]
        gateway=next(i for i,c in enumerate(ups) if 'gateway' in c)
        reader=next(i for i,c in enumerate(ups) if 'reader' in c)
        runners=next(i for i,c in enumerate(ups) if 'worker' in c)
        self.assertLess(gateway,reader);self.assertLess(reader,runners)
        self.assertEqual(ups[reader][-1],'reader');self.assertNotIn('--timeout',ups[reader])
        self.assertFalse(any('reader' in c for i,c in enumerate(ups) if i!=reader))
        self.docker.calls.clear();self.docker.fail_health=True
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=[c for c in self.docker.calls if 'up' in c and 'reader' in c][-1]
        self.assertEqual(restored[restored.index('--timeout')+1],'30')

    def test_the_editor_lane_rolls_on_its_own_before_the_job_runners(self):
        # Its queue drains in two minutes at most, and customers are waiting on it; a deck's ten minutes are the worker's.
        self.deploy('platform',10)
        ups=[c for c in self.docker.calls if 'up' in c]
        gateway=next(i for i,c in enumerate(ups) if 'gateway' in c)
        editor=next(i for i,c in enumerate(ups) if 'editor' in c)
        runners=next(i for i,c in enumerate(ups) if 'worker' in c)
        self.assertLess(gateway,editor);self.assertLess(editor,runners)
        self.assertEqual(ups[editor][-1],'editor');self.assertNotIn('--timeout',ups[editor])
        self.assertFalse(any('editor' in c for i,c in enumerate(ups) if i!=editor))
        self.docker.calls.clear();self.docker.fail_health=True
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=[c for c in self.docker.calls if 'up' in c and 'editor' in c][-1]
        self.assertEqual(restored[restored.index('--timeout')+1],'30')

    def test_a_restored_release_from_before_the_editor_lane_stops_the_newer_one(self):
        _,old=self.deploy('platform',10)
        self.docker.stacks[old['release_id']]=['db','redis','init','api','worker','batches','reader','cleanup','bot','gateway']
        self.docker.calls.clear();self.docker.fail_health=True;self.docker.editor='e'*12
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=self.docker.calls[next(i for i,c in enumerate(self.docker.calls) if 'up' in c and 'gateway' in c)+1:]
        self.assertFalse(any('up' in c and 'editor' in c for c in restored))
        self.assertIn(['docker','stop','--time','30','e'*12],restored)
        self.assertTrue(any('up' in c and 'reader' in c for c in restored))
        self.assertEqual(self.state('platform')['active'],old)

    def test_the_ai_lane_rolls_on_its_own_after_the_editor_and_before_the_worker(self):
        # While it drains its deck the old worker still takes AI jobs, and the reverse.
        self.deploy('platform',10)
        ups=[c for c in self.docker.calls if 'up' in c]
        editor=next(i for i,c in enumerate(ups) if 'editor' in c)
        lane=next(i for i,c in enumerate(ups) if 'ai-worker' in c)
        runners=next(i for i,c in enumerate(ups) if 'worker' in c)
        self.assertLess(editor,lane);self.assertLess(lane,runners)
        self.assertEqual(ups[lane][-1],'ai-worker');self.assertNotIn('--timeout',ups[lane])
        self.assertFalse(any('ai-worker' in c for i,c in enumerate(ups) if i!=lane))
        self.docker.calls.clear();self.docker.fail_health=True
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=[c for c in self.docker.calls if 'up' in c and 'ai-worker' in c][-1]
        self.assertEqual(restored[restored.index('--timeout')+1],'30')

    def test_a_restored_release_from_before_the_ai_lane_stops_the_newer_one(self):
        # Its worker runs every job again; the newer lane would run AI jobs on newer code.
        _,old=self.deploy('platform',10)
        self.docker.stacks[old['release_id']]=['db','redis','init','api','worker','batches','reader','editor','cleanup','bot','gateway']
        self.docker.calls.clear();self.docker.fail_health=True;self.docker.ai_worker='a'*12
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=self.docker.calls[next(i for i,c in enumerate(self.docker.calls) if 'up' in c and 'gateway' in c)+1:]
        self.assertFalse(any('up' in c and 'ai-worker' in c for c in restored))
        self.assertIn(['docker','stop','--time','30','a'*12],restored)
        self.assertTrue(any('up' in c and 'worker' in c for c in restored))
        self.assertEqual(self.state('platform')['active'],old)

    def test_a_restored_release_from_before_the_reader_stops_the_newer_reader(self):
        # Its stack has no reader to start, and the newer one would read for nobody.
        _,old=self.deploy('platform',10)
        self.docker.stacks[old['release_id']]=['db','redis','init','api','worker','batches','cleanup','bot','gateway']
        self.docker.calls.clear();self.docker.fail_health=True;self.docker.reader='f'*12
        with self.assertRaisesRegex(server.DeploymentError,'previous image restored'):
            self.deploy('platform',11)
        restored=self.docker.calls[next(i for i,c in enumerate(self.docker.calls) if 'up' in c and 'gateway' in c)+1:]
        self.assertFalse(any('up' in c and 'reader' in c for c in restored))
        self.assertIn(['docker','stop','--time','30','f'*12],restored)
        self.assertTrue(any('up' in c and 'worker' in c for c in restored))
        self.assertEqual(self.state('platform')['active'],old)

    def test_older_run_cannot_override_newer_release(self):
        self.deploy('web',13);active=self.state('web')['active']
        self.assertEqual(self.deploy('web',12)[0]['status'],'ignored_stale_release')
        self.assertEqual(self.state('web')['active'],active)

    def test_repeated_release_is_idempotent(self):
        bundle,meta=self.bundle('web',11)
        deployer=self.deployer('web');deployer.deploy(bundle);self.docker.calls.clear()
        self.assertEqual(deployer.deploy(bundle)['status'],'already_deployed')
        self.assertFalse(any('up' in c or 'load' in c for c in self.docker.calls))

    def test_bundle_cannot_be_deployed_to_the_other_component(self):
        bundle,_=self.bundle('platform',10)
        with self.assertRaisesRegex(server.DeploymentError,'different isolated project'):
            self.deployer('web').deploy(bundle)
        self.assertFalse(any('load' in c for c in self.docker.calls))

    def test_checksum_and_architecture_rejected_before_load(self):
        for kwargs in ({'corrupt':True},{'architecture':'arm64'}):
            with self.subTest(kwargs=kwargs),self.assertRaises(server.DeploymentError):
                self.deploy('web',2,**kwargs)
        self.assertFalse(any('load' in c for c in self.docker.calls))

    def test_unmanaged_project_is_not_adopted(self):
        self.docker.project_exists=True
        with self.assertRaisesRegex(server.DeploymentError,'unmanaged'):self.deploy('web',2)
        self.assertFalse(any('load' in c for c in self.docker.calls))

    def test_environment_permissions_and_development_flags_rejected(self):
        env=self.root/'platform/.env';env.chmod(0o644)
        with self.assertRaisesRegex(server.DeploymentError,'600'):self.deploy('platform',2)
        env.chmod(0o600);env.write_text(env.read_text().replace('DEBUG=0','DEBUG=1'))
        with self.assertRaisesRegex(server.DeploymentError,'Development'):self.deploy('platform',2)

    def test_archive_traversal_links_duplicates_and_missing_stack_rejected(self):
        for case in ('../escape','symlink','duplicate','missing-stack'):
            with self.subTest(case=case):
                target=Path(self.temp.name)/'bad.tgz'
                with tarfile.open(target,'w:gz') as archive:
                    item=tarfile.TarInfo('../escape' if case=='../escape' else 'release.json')
                    if case=='symlink':item.type=tarfile.SYMTYPE;item.linkname='/etc/passwd'
                    archive.addfile(item)
                    if case=='duplicate':archive.addfile(item)
                with tempfile.TemporaryDirectory() as dest,self.assertRaises(server.DeploymentError):
                    server.unpack(target,Path(dest))

    def test_same_project_lock_serializes_but_other_project_is_independent(self):
        with server.deployment_lock(self.root/'web'):
            with self.assertRaisesRegex(server.DeploymentError,'holds the lock'):
                with server.deployment_lock(self.root/'web',timeout=0):pass
            with server.deployment_lock(self.root/'platform',timeout=0):pass

    def test_loaded_image_identity_must_match(self):
        bundle,meta=self.bundle('platform',10)
        self.docker.loadable[meta['image']]='sha256:'+'0'*64
        self.docker.exports[meta['image']]=saved_image(meta['image'],'different-image',oci=True)[0]
        with self.assertRaisesRegex(server.DeploymentError,'identity mismatch'):
            self.deployer('platform').deploy(bundle)
        self.assertFalse((self.root/'platform/state.json').exists())

    def test_containerd_manifest_id_verifies_the_original_config_digest(self):
        bundle,meta=self.bundle('web',10)
        self.docker.loadable[meta['image']]='sha256:'+'b'*64
        self.docker.exports[meta['image']]=saved_image(meta['image'],meta['release_id'],oci=True)[0]
        self.assertEqual(self.deployer('web').deploy(bundle)['status'],'deployed')
        self.assert_only_project('web')

    def test_config_identity_matches_classic_and_oci_archives_and_rejects_other_tags(self):
        for oci in (False,True):
            content,identity=saved_image('docmaster-web:test','release',oci=oci)
            self.assertEqual(server.image_config_id(io.BytesIO(content),'docmaster-web:test'),identity)
            with self.assertRaisesRegex(server.DeploymentError,'Cannot verify'):
                server.image_config_id(io.BytesIO(content),'docmaster-web:other')

    def test_readiness_names_missing_settings_and_never_echoes_values(self):
        names=('DEPLOY_HOST','DEPLOY_USER','DEPLOY_SSH_KEY','DEPLOY_KNOWN_HOSTS')
        for ready in (False,True):
            with self.subTest(ready=ready),tempfile.TemporaryDirectory() as temp:
                output=Path(temp)/'out';summary=Path(temp)/'summary'
                env={k:v for k,v in os.environ.items() if not k.startswith('DEPLOY_')}
                env.update(GITHUB_OUTPUT=str(output),GITHUB_STEP_SUMMARY=str(summary))
                if ready:env.update({k:'sentinel-sensitive-value' for k in names})
                result=subprocess.run([sys.executable,str(DIRECTORY/'check_configuration.py')],env=env,capture_output=True,check=True)
                self.assertIn('configured='+str(ready).lower(),output.read_text())
                self.assertNotIn('sentinel-sensitive-value',summary.read_text()+result.stdout.decode()+result.stderr.decode())
                if not ready:
                    for name in names:self.assertIn(name,summary.read_text())
                    self.assertIn('no server connection was attempted',summary.read_text())

    def test_rejected_ssh_does_not_dump_a_broken_pipe_traceback(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            for name,code in [('ssh',255),('ssh-keygen',0)]:
                executable=folder/name
                executable.write_text('#!/bin/sh\nexit '+str(code)+'\n')
                executable.chmod(0o700)
            bundle=folder/'release.tar.gz';bundle.write_bytes(b'x'*1024*1024)
            env={**os.environ,'PATH':str(folder)+os.pathsep+os.environ['PATH'],
                 'DEPLOY_HOST':'server.example','DEPLOY_USER':'root',
                 'DEPLOY_SSH_KEY':'sentinel-private-value','DEPLOY_KNOWN_HOSTS':'sentinel-host-value',
                 'GITHUB_SHA':'a'*40,'GITHUB_RUN_ID':'20','GITHUB_RUN_ATTEMPT':'1'}
            result=subprocess.run([sys.executable,str(DIRECTORY/'client.py'),'web','--bundle',str(bundle)],
                                  env=env,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('SSH connection closed before release delivery',result.stderr)
            self.assertNotIn('Traceback',result.stderr)
            self.assertNotIn('sentinel-private-value',result.stdout+result.stderr)


class Retention(Releases):
    """Superseded releases, their images and old dumps must not fill the disk.

    Every deployment used to leave all three behind for good, so the disk
    filled until an unpack failed — a healthy build looking like a broken
    release. Reclaiming happens before anything is written, because the
    incoming archive has to fit.
    """

    def dumps(self, component='platform'):
        return sorted(p.name for p in (self.root / component / 'backups').glob('before-*.dump'))

    def releases(self, component='platform'):
        directory = self.root / component / 'releases'
        return sorted(p.name for p in directory.iterdir()) if directory.is_dir() else []

    def test_superseded_releases_and_their_images_are_removed(self):
        first = self.deploy('platform', 10)[1]
        second = self.deploy('platform', 11)[1]
        self.assertEqual(self.releases(), sorted([first['release_id'], second['release_id']]))

        third = self.deploy('platform', 12)[1]
        # The active release and the previous one rollback needs both survive.
        self.assertEqual(self.releases(), sorted([second['release_id'], third['release_id']]))
        self.assertNotIn(first['release_id'], self.releases())
        self.assertIn(['docker', 'image', 'rm', first['image']], self.docker.calls)

    def test_an_image_a_surviving_release_still_names_is_never_removed(self):
        kept = [self.deploy('platform', run)[1] for run in (10, 11, 12)]
        removals = [call[-1] for call in self.docker.calls if call[:3] == ['docker', 'image', 'rm']]
        for release in kept[1:]:
            self.assertNotIn(release['image'], removals, 'a live release lost its image')

    def test_a_failed_release_still_has_something_to_fall_back_to(self):
        """Reclaiming must never remove what a failed activation restores."""
        self.deploy('platform', 10)
        active = self.deploy('platform', 11)[1]
        self.docker.fail_health = True
        with self.assertRaisesRegex(server.DeploymentError, 'previous image restored'):
            self.deploy('platform', 12)

        self.assertEqual(self.state('platform')['active'], active)
        self.assertIn(active['release_id'], self.releases(), 'the restored release is still on disk')
        removals = [call[-1] for call in self.docker.calls if call[:3] == ['docker', 'image', 'rm']]
        self.assertNotIn(active['image'], removals, 'the restored image was reclaimed')

    def test_a_manual_rollback_still_has_its_target(self):
        self.deploy('platform', 10)
        self.deploy('platform', 11)
        self.deploy('platform', 12)
        target = self.state('platform')['previous']
        self.assertIn(target['release_id'], self.releases())
        result = self.deployer('platform').rollback()
        self.assertEqual(result['status'], 'rolled_back')
        self.assertEqual(self.state('platform')['active'], target)

    def test_only_the_newest_pre_activation_dumps_are_kept(self):
        for run in range(10, 10 + server.KEEP_BACKUPS + 3):
            self.deploy('platform', run)
        self.assertEqual(len(self.dumps()), server.KEEP_BACKUPS,
                         'a dump per deployment is what fills the disk')
        # The ones kept are the newest, not an arbitrary subset.
        self.assertEqual(self.dumps(), sorted(self.dumps())[-server.KEEP_BACKUPS:])

    def test_reclaiming_never_reaches_outside_this_component(self):
        self.deploy('platform', 10)
        self.deploy('web', 20)
        self.deploy('web', 21)
        web_releases, web_state = self.releases('web'), self.state('web')
        self.docker.calls.clear()

        for run in (11, 12, 13):
            self.deploy('platform', run)
        # The host serves other projects; this one only ever touches its own.
        self.assertEqual(self.releases('web'), web_releases)
        self.assertEqual(self.state('web'), web_state)
        self.assert_only_project('platform')
        self.assertFalse(any('prune' in call or 'system' in call for call in self.docker.calls))
        removals = [call[-1] for call in self.docker.calls if call[:3] == ['docker', 'image', 'rm']]
        self.assertTrue(removals, 'the platform did reclaim something')
        self.assertFalse([image for image in removals if 'web' in image])

    def test_a_deployment_survives_housekeeping_that_cannot_run(self):
        """A stale file that will not delete is not a reason to refuse a release."""
        self.deploy('platform', 10)
        self.deploy('platform', 11)
        broken = self.root / 'platform' / 'releases' / 'not-a-release'
        broken.mkdir()
        (broken / 'release.json').write_text('{ this is not json')
        result, meta = self.deploy('platform', 12)
        self.assertEqual(result['status'], 'deployed')
        self.assertEqual(self.state('platform')['active'], meta)

    def test_an_image_whose_release_directory_is_gone_is_still_reclaimed(self):
        """43 of these had piled up on the real server and filled the disk.

        An image outlives its release directory when the directory is cleaned
        up by hand or a deployment is interrupted, and nothing would ever have
        removed it.
        """
        self.deploy('platform', 10)
        self.deploy('platform', 11)
        orphan = 'docmaster-platform:orphaned-9-1'
        self.docker.images[orphan] = 'sha256:' + 'c' * 64
        self.deploy('platform', 12)
        self.assertNotIn(orphan, self.docker.images, 'an orphaned image was left behind')

    def test_the_sweep_stays_inside_this_components_tags(self):
        self.deploy('platform', 10)
        self.deploy('platform', 11)
        stranger = 'someone-elses-project:latest'
        web_image = 'docmaster-web:not-this-component-1-1'
        self.docker.images[stranger] = 'sha256:' + 'd' * 64
        self.docker.images[web_image] = 'sha256:' + 'e' * 64
        self.deploy('platform', 12)
        self.assertIn(stranger, self.docker.images, 'another project lost an image')
        self.assertIn(web_image, self.docker.images, 'the other component lost an image')

    def test_delivered_script_directories_are_bounded_but_kept(self):
        """The documented manual rollback is run from one of these."""
        root = self.root / 'platform' / 'incoming'
        root.mkdir(parents=True, exist_ok=True)
        for index in range(server.KEEP_BACKUPS + 4):
            delivery = root / f'delivery-{index}'
            delivery.mkdir()
            (delivery / 'server.py').write_text('# delivered deploy script\n')
            os.utime(delivery, (index, index))
        self.deployer('platform').reclaim({'active': None, 'previous': None})

        remaining = sorted(p.name for p in root.iterdir())
        self.assertEqual(len(remaining), server.KEEP_BACKUPS)
        self.assertIn(f'delivery-{server.KEEP_BACKUPS + 3}', remaining, 'the newest survived')
        self.assertNotIn('delivery-0', remaining)

    def test_nothing_is_reclaimed_on_a_first_deployment(self):
        deployer = self.deployer('platform')
        deployer.reclaim({'active': None, 'previous': None, 'last_run': [0, 0]})
        self.assertFalse([c for c in self.docker.calls if c[:3] == ['docker', 'image', 'rm']])


class ManualReclaim(unittest.TestCase):
    """The recovery tool for a disk that is already full.

    The protocol reclaims on every deployment, but it runs on the server and
    so needs room to land there first. This is what breaks that deadlock, and
    it has to behave on a box where things are already broken.
    """

    def setUp(self):
        spec = importlib.util.spec_from_file_location('deployment_reclaim', DIRECTORY / 'reclaim.py')
        self.reclaim = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.reclaim)
        # `self.reclaim.subprocess` is the one global subprocess module, so a
        # patched `run` would leak into every later test in the process.
        self.real_run = subprocess.run
        self.addCleanup(setattr, subprocess, 'run', self.real_run)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'platform'
        for name in ('releases', 'backups', 'incoming'):
            (self.root / name).mkdir(parents=True)
        self.ids = [f'release{i}-{i}-1' for i in range(8)]
        for release_id in self.ids:
            directory = self.root / 'releases' / release_id
            directory.mkdir()
            (directory / 'release.json').write_text(
                json.dumps({'release_id': release_id, 'image': f'docmaster-platform:{release_id}'}))
            (directory / 'payload').write_bytes(b'x' * 2048)
        for index in range(9):
            path = self.root / 'backups' / f'before-{1000 + index:019d}.dump'
            path.write_bytes(b'PGDMP' + b'y' * 4096)
            os.utime(path, (index, index))
        for index in range(7):
            delivery = self.root / 'incoming' / f'delivery-{index}'
            delivery.mkdir()
            (delivery / 'server.py').write_bytes(b'z' * 1024)
            os.utime(delivery, (index, index))
        (self.root / 'state.json').write_text(json.dumps({
            'active': {'release_id': self.ids[7], 'image': f'docmaster-platform:{self.ids[7]}'},
            'previous': {'release_id': self.ids[6], 'image': f'docmaster-platform:{self.ids[6]}'},
            'pending': None, 'last_run': [7, 1]}))

    def tearDown(self):
        self.temp.cleanup()

    def run_tool(self, *extra):
        sys.argv = ['reclaim.py', '--component', 'platform', '--root', str(self.root), *extra]
        stdout, sys.stdout = sys.stdout, io.StringIO()
        try:
            self.reclaim.main()
            return sys.stdout.getvalue()
        finally:
            sys.stdout = stdout

    def names(self, folder):
        return sorted(p.name for p in (self.root / folder).iterdir())

    def test_reporting_removes_nothing(self):
        output = self.run_tool()
        self.assertIn('Would free', output)
        self.assertIn('Re-run with --apply', output)
        self.assertEqual(len(self.names('releases')), 8, 'a report must not delete')
        self.assertEqual(len(self.names('backups')), 9)

    def test_applying_keeps_exactly_what_a_rollback_needs(self):
        self.run_tool('--apply')
        self.assertEqual(self.names('releases'), sorted([self.ids[6], self.ids[7]]))
        self.assertEqual(len(self.names('backups')), self.reclaim.KEEP)
        self.assertEqual(len(self.names('incoming')), self.reclaim.KEEP)
        # The newest are the ones kept, not an arbitrary subset.
        self.assertEqual(self.names('backups')[-1], f'before-{1008:019d}.dump')
        self.assertEqual(self.names('incoming')[-1], 'delivery-6')
        self.assertTrue((self.root / 'state.json').is_file())

    def test_an_unreachable_docker_still_frees_the_disk(self):
        """Freeing space is the point; a stranded image is reported, not fatal."""
        self.reclaim.subprocess.run = lambda *a, **k: (_ for _ in ()).throw(OSError('no docker'))
        output = self.run_tool('--apply')
        self.assertEqual(self.names('releases'), sorted([self.ids[6], self.ids[7]]))
        self.assertIn('image(s) were left in place', output)

    def test_it_reports_unreferenced_images_in_our_own_namespace(self):
        """The real server had 43 of these holding 30 GB."""
        listing = 'docmaster-platform:orphan-1-1\t1.7GB\ndocmaster-platform:orphan-2-1\t1.7GB\n'
        self.reclaim.subprocess.run = lambda *a, **k: type(
            'R', (), {'stdout': listing if 'images' in a[0] else '', 'returncode': 0})()
        output = self.run_tool()
        self.assertIn('orphan', output)
        self.assertIn('docmaster-platform:orphan-1-1', output)
        self.assertIn('2 unreferenced image(s)', output)

    def test_running_it_twice_is_a_no_op(self):
        self.run_tool('--apply')
        self.assertIn('Nothing to reclaim', self.run_tool())

    def test_it_refuses_a_directory_that_is_not_a_component(self):
        with self.assertRaises(SystemExit):
            sys.argv = ['reclaim.py', '--component', 'platform', '--root', str(self.root / 'nope')]
            self.reclaim.main()
