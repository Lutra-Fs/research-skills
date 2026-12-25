"""Regression tests for project boundaries, recovery and public CLI behavior."""
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/literature'))
import acquisition as acq
import cli
import credentials
import institutional
import workflows as w
from store import Project,Error,writer_lock
from pypdf import PdfWriter
from pypdf.generic import NameObject,DictionaryObject,DecodedStreamObject

FIXTURE_ADAPTER=Path(__file__).parent/'fixtures/example_adapter.py'


def setUpModule():
    # Keep the institutional adapter loader away from the host's ~/.config and env.
    global _HOME,_ENV
    _HOME=tempfile.TemporaryDirectory();_ENV=mock.patch.dict(os.environ,{'HOME':_HOME.name});_ENV.start()
    os.environ.pop(institutional.PLUGIN_ENV_VAR,None);institutional.reset_institution_adapter()


def tearDownModule():
    institutional.reset_institution_adapter();_ENV.stop();_HOME.cleanup()


def pdf(path,doi='10.1000/test'):
    writer=PdfWriter();writer.add_blank_page(width=300,height=300)
    writer.add_metadata({'/Title':'An education paper','/Author':'Jane Doe','/Subject':'doi: '+doi})
    with path.open('wb') as handle:writer.write(handle)
    return path


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project(self.root,create=True,writable=True)
        self.row={'id':'r1','title':'An education paper','authors':['Jane Doe'],'doi':'10.1000/test','year':2024}
        w.import_records(self.project,[self.row])
        credentials._LOADED=True;credentials._RUNTIME=None;credentials.CACHE.clear()
    def tearDown(self):self.project.close();self.tmp.cleanup()
    def run_cli(self,*args):
        out=io.StringIO()
        with redirect_stdout(out):code=cli.main(['--project',str(self.root),*args])
        return code,out.getvalue()

    def test_search_keeps_provider_failure_and_stable_non_doi_identity(self):
        hit={'source':'openalex','id':'W1','title':'Paper without a DOI','pdf_url':'https://example.org/p.pdf?token=SECRET&article=42'}
        with mock.patch.dict(w.SOURCES,{'oa':('OpenAlex',lambda q,n:{'data':[hit]}),'s2':('S2',lambda q,n:{'error':'HTTP 429','data':[]})}):
            for _ in range(2):
                data,code=w.search_records('education',['oa','s2'],5,self.project)
                self.assertEqual(code,1);self.assertEqual(data['providers']['s2']['status'],'failed')
        self.assertEqual(len(self.project.rows('SELECT id FROM records')),2)
        self.assertEqual(len(self.project.rows('SELECT id FROM hits')),2)
        self.assertNotIn('SECRET',self.project.path.read_bytes().decode('latin1'))
        self.assertIn('article=42',self.project.rows('SELECT metadata FROM hits')[0]['metadata'])

    def test_search_cache_replays_success_and_retries_failure(self):
        calls=[]
        def oa(q,n):calls.append(q);return {'data':[{'source':'openalex','id':'W1','title':'Cached paper'}]}
        with mock.patch.dict(os.environ,{'LITERATURE_SEARCH_CACHE':str(self.root/'cache')}), \
             mock.patch.dict(w.SOURCES,{'oa':('OpenAlex',oa),'s2':('S2',lambda q,n:calls.append(q) or {'error':'HTTP 429','data':[]})}):
            w.search_records('Teacher  workload',['oa','s2'],5)
            data,_=w.search_records('teacher workload',['oa','s2'],5)
        self.assertEqual(len(calls),3)
        self.assertTrue(data['providers']['oa']['cached']);self.assertEqual(data['providers']['oa']['count'],1)
        self.assertNotIn('cached',data['providers']['s2'])

    def test_show_pages_report_totals_and_selected_files_include_missing(self):
        with self.project.db:
            for i in range(60):self.project.put({'id':f'p{i}','title':f'Paper {i}','doi':f'10.1/{i}'})
        _,text=self.run_cli('show');out=json.loads(text)
        self.assertEqual(len(out['data']),50);self.assertEqual(out['page']['total'],61);self.assertEqual(out['page']['next_offset'],50)
        self.run_cli('select','p59','--reason','anchor: test')
        _,text=self.run_cli('show','--selected');out=json.loads(text)
        self.assertEqual([r['id'] for r in out['data']],['p59']);self.assertIsNone(out['page']['next_offset'])
        _,text=self.run_cli('files','--selected');rows=json.loads(text)['data']
        self.assertEqual([(r['record_id'],r['availability']) for r in rows],[('p59','missing')])
        with mock.patch.object(acq,'resolve_citation',return_value={**self.row,'status':'institutional_required','attempts':[],'error':'no public PDF'}):
            code,text=self.run_cli('acquire','p59')
        out=json.loads(text)
        self.assertEqual(code,4);self.assertEqual(out['data']['missing_ids'],['p59']);self.assertIn('0 of 1',out['errors'][0]['message'])

    def test_doi_conflicting_chapters_stay_separate(self):
        with self.project.db:
            a=self.project.put({'id':'c1','title':'Chapter one','item_type':'chapter','doi':'10.1234/book','pages':'1-10'})
            b=self.project.put({'id':'c2','title':'Chapter two','item_type':'chapter','doi':'10.1234/book','pages':'11-20'})
        self.assertNotEqual(a,b)

    def test_empty_input_and_unknown_ids_cannot_mutate_project(self):
        before=self.project.path.read_bytes()
        p=self.root/'empty.json';p.write_text('[]')
        self.assertEqual(self.run_cli('import','--input',str(p))[0],2)
        self.assertEqual(self.run_cli('acquire','missing')[0],2)
        self.assertEqual(self.run_cli('acquire')[0],2)
        self.assertEqual(before,self.project.path.read_bytes())

    def test_repeat_failed_acquisition_is_a_real_retry(self):
        result={**self.row,'status':'not_found','attempts':[]}
        with mock.patch.object(acq,'resolve_citation',return_value=result) as call:
            w.acquire(self.project,['r1']);w.acquire(self.project,['r1'])
        self.assertEqual(call.call_count,2)
        self.assertEqual(len(self.project.rows('SELECT id FROM attempts')),2)

    def test_later_failure_does_not_erase_full_text_and_skip_adds_no_attempt(self):
        original=pdf(self.root/'source.pdf')
        w.attach(self.project,'r1',original)
        before=len(self.project.rows('SELECT id FROM attempts'))
        data,code=w.acquire(self.project,['r1'])
        self.assertEqual(data[0]['status'],'existing');self.assertEqual(code,0)
        self.assertEqual(len(self.project.rows('SELECT id FROM attempts')),before)
        with mock.patch.object(acq,'resolve_citation',return_value={**self.row,'status':'not_found','attempts':[]}):
            w.acquire(self.project,['r1'],refresh=True)
        self.assertEqual(self.project.view('r1')['full_text_status'],'available')
        self.assertEqual(self.project.view('r1')['latest_attempt']['status'],'not_found')

    def test_corrupt_registered_file_is_preserved_and_not_available(self):
        first,_=w.attach(self.project,'r1',pdf(self.root/'source.pdf'))
        path=Path(first['file_path']);path.write_bytes(b'not a PDF any more')
        before=len(self.project.rows('SELECT id FROM attempts'))
        with mock.patch.object(acq,'resolve_citation',side_effect=AssertionError('No automatic network retry')):
            data,code=w.acquire(self.project,['r1'])
        self.assertEqual(code,3);self.assertEqual(data[0]['status'],'existing_unverified')
        self.assertEqual(self.project.view('r1')['full_text_status'],'invalid')
        self.assertEqual(self.project.available('r1'),[])
        self.assertEqual(path.read_bytes(),b'not a PDF any more')
        self.assertEqual(len(self.project.rows('SELECT id FROM attempts')),before)

    def test_valid_local_annotation_is_rechecked_without_republishing(self):
        first,_=w.attach(self.project,'r1',pdf(self.root/'source.pdf'))
        path=Path(first['file_path']);path.write_bytes(path.read_bytes()+b'\nlocal annotation\n')
        edited=path.read_bytes()
        with mock.patch.object(acq,'resolve_citation',side_effect=AssertionError('No download needed')):
            data,code=w.acquire(self.project,['r1'])
        self.assertEqual(code,0);self.assertEqual(data[0]['status'],'existing')
        self.assertFalse(data[0]['files'][0]['original_hash_matches'])
        self.assertTrue(data[0]['files'][0]['current_validation']['accepted'])
        self.assertEqual(self.project.view('r1')['full_text_status'],'available')
        self.assertEqual(path.read_bytes(),edited)

    def test_trusted_source_cannot_attest_changed_wrong_identity(self):
        first,_=w.attach(self.project,'r1',pdf(self.root/'source.pdf'),
                         trusted_source='https://library.example.edu/item/1',reason='Checked work and edition')
        path=Path(first['file_path']);pdf(path,'10.1000/other')
        replacement=path.read_bytes()
        with mock.patch.object(acq,'resolve_citation',side_effect=AssertionError('Preserve unverified replacement')):
            data,code=w.acquire(self.project,['r1'])
        self.assertEqual(code,3);self.assertEqual(self.project.view('r1')['full_text_status'],'unverified')
        self.assertFalse(data[0]['files'][0]['current_validation']['accepted'])
        self.assertEqual(path.read_bytes(),replacement)
        self.assertEqual(self.run_cli('validate')[0],1)

    def test_unchanged_registered_bytes_reuse_saved_validation(self):
        w.attach(self.project,'r1',pdf(self.root/'source.pdf'))
        with mock.patch.object(acq,'validate_pdf',side_effect=AssertionError('Saved acceptance suffices')):
            self.assertEqual(len(self.project.available('r1')),1)

    def test_trusted_source_is_not_fake_identity(self):
        source=pdf(self.root/'other.pdf','10.1000/other')
        data,code=w.attach(self.project,'r1',source,trusted_source='https://library.example.edu/item/1',reason='Agent checked the entitled work and edition')
        self.assertEqual(code,0)
        self.assertIsNone(data['validation']['identity_match'])
        self.assertEqual(data['validation']['identity_status'],'not_checked')
        self.assertEqual(data['validation']['accepted_by'],'trusted_source')
        self.assertEqual(self.run_cli('validate')[0],0)

    def test_wrong_public_pdf_is_rejected(self):
        data,code=w.attach(self.project,'r1',pdf(self.root/'wrong.pdf','10.1000/wrong'))
        self.assertEqual(code,1);self.assertEqual(self.project.file_rows(),[])

    def test_file_published_before_db_failure_recovers_without_redownload(self):
        source=pdf(self.root/'source.pdf')
        with mock.patch.object(w,'_register_prepared',side_effect=RuntimeError('crash')):
            with self.assertRaises(RuntimeError):w.attach(self.project,'r1',source)
        self.assertEqual(self.project.file_rows(),[])
        self.assertEqual(len(list((self.root/'papers').glob('*.pdf'))),1)
        w.recover(self.project)
        self.assertEqual(len(self.project.available('r1')),1)
        self.assertEqual(list((self.root/'.literature-staging').iterdir()),[])

    def test_prepare_before_file_publication_recovers(self):
        source=pdf(self.root/'source.pdf')
        with mock.patch.object(w.os,'link',side_effect=OSError('crash')):
            with self.assertRaises(OSError):w.attach(self.project,'r1',source)
        w.recover(self.project)
        self.assertEqual(len(self.project.available('r1')),1)

    def test_local_edit_and_same_name_conflict_are_preserved(self):
        source=pdf(self.root/'source.pdf')
        first,_=w.attach(self.project,'r1',source)
        path=Path(first['file_path']);path.write_bytes(path.read_bytes()+b'\nlocal annotation\n')
        edited=path.read_bytes()
        second,_=w.attach(self.project,'r1',source)
        self.assertEqual(path.read_bytes(),edited)
        self.assertNotEqual(first['file_path'],second['file_path'])

    def test_lock_contention_and_release(self):
        with writer_lock(self.root):
            code,text=self.run_cli('select','r1','--reason','Relevant')
            self.assertEqual(code,75)
        self.assertEqual(self.run_cli('select','r1','--reason','Relevant')[0],0)

    def test_dry_run_neither_creates_database_nor_resolves(self):
        empty=self.root/'empty';empty.mkdir()
        with mock.patch.object(acq,'resolve_citation',side_effect=AssertionError):
            self.assertEqual(self.run_cli('acquire','r1','--dry-run')[0],0)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['search','x','--project',str(empty),'--dry-run']),0)
        self.assertEqual(list(empty.iterdir()),[])

    def test_import_does_not_accept_nonfiles_formats(self):
        source=self.root/'batch.jsonl';source.write_text(json.dumps(self.row))
        before=self.project.path.read_bytes()
        self.assertEqual(self.run_cli('import','--input',str(source),'--format','paths')[0],2)
        self.assertEqual(before,self.project.path.read_bytes())

    def test_ris_chapter_round_trip_preserves_identity_range_edition(self):
        with self.project.db:
            rid=self.project.put({'id':'chapter-1','title':'Factors affecting learning','item_type':'chapter','container_title':'Learning','chapter_number':2,'authors':['Doe, Jane'],'year':2023,'isbn':'9781234567897','edition':'3','pages':'8-14','candidate_urls':['https://example.org/chapter']})
        out=self.root/'export.ris';out.write_text(cli.rows_export([self.project.get(rid)],'ris'))
        imported=w.load_input(str(out))[0]
        # Chapter number is carried explicitly through an N1 structured context tag.
        self.assertEqual(imported['request_id'],rid)
        self.assertEqual(imported['pages'],'8-14');self.assertEqual(imported['edition'],'3')
        self.assertEqual(imported['container_title'],'Learning')
        self.assertEqual(imported['chapter_number'],2)
        with self.project.db:self.assertEqual(self.project.put(imported),rid)

    def test_selection_state_stays_only_in_records_column(self):
        with self.project.db:
            rid=self.project.put({'id':'selected-1','title':'An education paper','selection':'selected','selection_reason':'Syllabus requirement'})
        row=self.project.rows('SELECT citation,selection,reason FROM records WHERE id=?',(rid,))[0]
        citation=json.loads(row['citation'])
        self.assertEqual(row['selection'],'selected')
        self.assertEqual(row['reason'],'Syllabus requirement')
        self.assertNotIn('selection',citation)
        self.assertNotIn('selection_reason',citation)

    def test_similarity_retains_both_ids(self):
        with self.project.db:self.project.put({'id':'r2','title':self.row['title']})
        pair=w.similar(self.project,.8)[0]
        self.assertEqual({pair['left_id'],pair['right_id']},{'r1','r2'})

    def test_json_export_roundtrip_preserves_course_context(self):
        row={**self.row,'id':'r3','doi':'10.1000/context','teaching_week':7,'priority':'required','evidence_sources':['native-ris','slide 4']}
        w.import_records(self.project,[row])
        exported=cli.rows_export([self.project.get('r3')],'jsonl')
        path=self.root/'context.jsonl';path.write_text(exported)
        result=w.load_input(str(path))[0]
        self.assertEqual(result['teaching_week'],7);self.assertEqual(result['priority'],'required')
        self.assertEqual(result['evidence_sources'],row['evidence_sources'])

    def test_doi_merge_preserves_legacy_alias_and_selection(self):
        self.run_cli('select','r1','--reason','Relevant')
        with self.project.db:rid=self.project.put({**self.row,'id':'alternate'})
        self.assertEqual(rid,'r1');self.assertEqual(self.project.get('alternate')['id'],'r1')
        self.assertEqual(self.project.view('r1')['selection'],'selected')

    def test_bibliography_on_page_three_cannot_establish_document_doi(self):
        path=self.root/'references.pdf';writer=PdfWriter()
        for text in ['A different paper','Methods','References: doi: 10.1000/test']:
            page=writer.add_blank_page(width=300,height=300)
            page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})})})
            stream=DecodedStreamObject();stream.set_data(f'BT /F1 12 Tf 20 200 Td ({text}) Tj ET'.encode())
            page[NameObject('/Contents')]=writer._add_object(stream)
        with path.open('wb') as h:writer.write(h)
        self.assertFalse(w.validation(path,self.row)['accepted'])

    def test_ris_without_ids_does_not_collide_across_lists(self):
        one=self.root/'one.ris';two=self.root/'two.ris'
        one.write_text('TY  - JOUR\nTI  - First paper\nER  -\n')
        two.write_text('TY  - JOUR\nTI  - Second paper\nER  -\n')
        a=w.import_records(self.project,w.load_input(str(one)))['records'][0]['id']
        b=w.import_records(self.project,w.load_input(str(two)))['records'][0]['id']
        self.assertNotEqual(a,b)

    def test_credentials_are_shared_and_not_read_for_doctor(self):
        fake=mock.Mock();fake.load_codex_env_value.return_value='pass://test';fake.read_pass_secret.return_value='secret'
        with mock.patch.object(credentials,'runtime',return_value=fake):
            credentials.provider_key('openalex')
            acq._provider_api_key(uri_env_var='OPENALEX_API_KEY_PASS_URI',reason='resolve')
            self.assertEqual(fake.read_pass_secret.call_count,1)
        with mock.patch.object(credentials,'runtime',side_effect=AssertionError):
            self.assertEqual(self.run_cli('doctor')[0],0)

    def test_arbitrary_cwd_and_relocated_symlink(self):
        source=Path(__file__).parents[1]
        bundle=self.root/'bundle';bundle.mkdir()
        destination=bundle/'literature-acquisition/scripts/literature'
        shutil.copytree(source/'scripts/literature',destination,ignore=shutil.ignore_patterns('__pycache__'))
        review=bundle/'literature-review/scripts';review.mkdir(parents=True)
        (review/'literature').symlink_to('../../literature-acquisition/scripts/literature')
        # The child inherits the isolated HOME (no default adapter) and no plugin env var.
        self.assertNotIn(institutional.PLUGIN_ENV_VAR,os.environ)
        result=subprocess.run([sys.executable,str(review/'literature/cli.py'),'sources'],cwd='/',capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout)['data']['search'][0]['id'],'oa')

    def test_access_reports_unconfigured_adapter_then_adapter_entry(self):
        w.import_records(self.project,[{**self.row,'candidate_urls':['https://library.example.edu/find/full-text?rft_id=info:doi/10.1000/test']}])
        code,out=self.run_cli('access','r1')
        data=json.loads(out)['data'];self.assertEqual(code,0);self.assertEqual(data['status'],'needs_action')
        self.assertIsNone(data['entry_url']);self.assertEqual(data['candidate_urls'],[])
        self.assertEqual(data['institutional_adapter'],{'configured':False})
        self.assertIn('LITERATURE_INSTITUTION_PLUGIN',data['next_action'])
        with mock.patch.dict(os.environ,{institutional.PLUGIN_ENV_VAR:str(FIXTURE_ADAPTER)}), \
             mock.patch.object(institutional,'_is_resolved_public_https_url',return_value=True):
            institutional.reset_institution_adapter()
            try:
                code,out=self.run_cli('access','r1')
                data=json.loads(out)['data'];self.assertEqual(code,0)
                self.assertEqual(data['entry_url'],'https://go.openathens.net/redirector/example.edu?url=https%3A%2F%2Fdoi.org%2F10.1000%2Ftest')
                self.assertEqual(data['recorded_url'],'https://doi.org/10.1000/test')
                self.assertEqual(data['candidate_urls'],self.project.get('r1')['candidate_urls'])
                self.assertEqual(len(data['candidate_urls']),1)
                self.assertEqual(data['institutional_adapter'],{'configured':True,'id':'example-edu','login_skill':'example-login'})
            finally:
                institutional.reset_institution_adapter()

    def test_invalid_configured_adapter_fails_loud_for_resolve(self):
        broken=self.root/'broken_adapter.py';broken.write_text('{not python')
        with mock.patch.dict(os.environ,{institutional.PLUGIN_ENV_VAR:str(broken)}):
            institutional.reset_institution_adapter()
            try:
                code,out=self.run_cli('resolve','r1')
            finally:
                institutional.reset_institution_adapter()
        envelope=json.loads(out);self.assertEqual(code,1)
        self.assertEqual(envelope['errors'][0]['code'],'invalid_institution_adapter')
        self.assertEqual(self.project.rows('SELECT id FROM attempts'),[])


if __name__=='__main__':unittest.main()
