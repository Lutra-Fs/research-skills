#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "requests>=2.32,<3",
#   "pypdf>=6,<8",
# ]
# ///
"""Shared, local CLI for literature review and acquisition.

Run it as ``uv run "<SKILL_ROOT>/scripts/literature/cli.py" <command>``: uv reads the PEP 723 block
above and provisions ``requests`` and ``pypdf`` on a Python 3.11+ interpreter. Inside an activated
virtual environment built from ``scripts/literature/requirements.txt``, ``python3 cli.py`` behaves
the same way. Keep the two dependency lists in sync (tests/test_cli.py checks it).
"""
from pathlib import Path
import argparse
import contextlib
import csv
import importlib.util
import io
import json
import sqlite3
import sys

# Resolve the directory symlink before importing the single shared runtime.
sys.path.insert(0,str(Path(__file__).resolve().parent))

DESCRIPTIONS = {
  'doctor':'Inspect local runtime and optional credentials adapter without reading secrets',
  'sources':'List supported search and resolution sources', 'search':'Search scholarly sources, optionally saving project facts',
  'import':'Import external RIS, JSON or JSONL citations', 'show':'Read exact records or a bounded project list',
  'select':'Select records for review', 'exclude':'Exclude records with a reason', 'similar':'Suggest similar titles without merging',
  'resolve':'Locate full-text candidates for exact project records', 'acquire':'Get and validate full text for an explicit selection',
  'access':'Produce institutional entry points and validate supplied page evidence',
  'attach':'Validate, preserve and register a downloaded PDF', 'validate':'Validate a PDF or project files',
  'files':'Query registered paths and actual file existence', 'history':'Read searches, hits and acquisition attempts',
  'export':'Export records as JSONL, RIS or CSV',
  'details':'Read an exact Semantic Scholar paper ID or DOI:identifier'}
# Global options that take a value, for inferring the subcommand before argparse runs.
_VALUE_OPTIONS = ('--project', '--format')
DEPENDENCY_REMEDY = ('Run through uv (`uv run "<SKILL_ROOT>/scripts/literature/cli.py" ...`), which installs the '
                     'PEP 723 dependencies on Python 3.11+, or install scripts/literature/requirements.txt into the '
                     'active virtual environment')


def emit(command, data=None, *, code=0, errors=None, output='json', meta=None):
    from net import redact_for_output
    meta = meta or {}
    errors = errors or (meta.get('errors') if code else None)
    if code and not errors:
        if code==3:
            errors=[{'code':'integrity_blocked','message':'Inspect the affected local files; existing data was preserved',
                     'next_action':'validate/inspect, then attach verified bytes or explicitly refresh to a separate copy'}]
        else:
            errors=[{'code':'needs_action' if code==4 else 'partial_failure','message':'Inspect the provider or record outcomes in data','next_action':'access/attach or doctor' if code==4 else 'history/validate, then retry the explicit selection'}]
    envelope=redact_for_output({'schema_version':1,'command':command,'ok':code==0,'data':data,
                               'errors':errors or [],'exit_code':code})
    # Paging and warnings ride in the one JSON envelope so merged streams stay parseable.
    if meta.get('page'):envelope['page']=redact_for_output(meta['page'])
    if meta.get('warnings'):envelope['warnings']=redact_for_output(meta['warnings'])
    if output=='json' or code:
        print(json.dumps(envelope,ensure_ascii=False))
    elif output=='paths':
        for row in data if isinstance(data,list) else []:
            if row.get('file_path') and row.get('exists',True):
                print(row['file_path'])
    else:
        print(json.dumps(envelope,ensure_ascii=False,indent=2))


class Parser(argparse.ArgumentParser):
    def error(self,message):
        from store import Error
        raise Error(message)


def common(parser):
    parser.add_argument('--project',default=argparse.SUPPRESS,help='Existing project directory containing literature.sqlite')
    parser.add_argument('--format',choices=['json','text','paths'],default=argparse.SUPPRESS,help='stdout format; errors always use JSON')
    parser.add_argument('--dry-run',action='store_true',default=argparse.SUPPRESS,help='Preview without network, credentials, database writes or files')


def selection(parser):
    parser.add_argument('ids',nargs='*',help='Exact record IDs')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--selected',action='store_true')
    group.add_argument('--all',action='store_true')


def build_parser():
    p=Parser(description=__doc__)
    p.set_defaults(project=None,format='json',dry_run=False)
    common(p)
    subs=p.add_subparsers(dest='command',required=True,parser_class=Parser)
    parsers={}
    for name,description in DESCRIPTIONS.items():
        sub=subs.add_parser(name,help=description,description=description);common(sub);parsers[name]=sub
    sub=parsers['search'];sub.add_argument('query');sub.add_argument('--source',default='oa',help='Comma-separated oa,s2,cr,pm,eric,trove or all');sub.add_argument('--limit',type=int,default=10,help='Maximum hits per source, 1–100')
    parsers['import'].add_argument('--input',required=True,help='RIS/JSON/JSONL file or - for JSON stdin')
    for name in ['show','files','history']:
        parsers[name].add_argument('ids',nargs='*');parsers[name].add_argument('--limit',type=int,default=50);parsers[name].add_argument('--offset',type=int,default=0)
    parsers['show'].add_argument('--selected',action='store_true')
    parsers['files'].add_argument('--selected',action='store_true',help='Every selected record, including those with no registered file')
    parsers['history'].add_argument('--kind',choices=['attempts','searches','hits'],default='attempts')
    parsers['history'].add_argument('--search-id')
    for name in ['select','exclude','resolve','acquire','export']:
        selection(parsers[name])
    for name in ['select','exclude']:
        parsers[name].add_argument('--reason',required=True)
    for name in ['resolve','acquire','details']:
        parsers[name].add_argument('--timeout',type=int,default=30)
    parsers['acquire'].add_argument('--refresh',action='store_true',help='Try another acquisition even if a registered file exists; preserve it')
    parsers['similar'].add_argument('--threshold',type=float,default=.88)
    parsers['similar'].add_argument('--limit',type=int,default=50)
    parsers['similar'].add_argument('--offset',type=int,default=0)
    sub=parsers['access'];sub.add_argument('id');sub.add_argument('--page',help='JSON page evidence with page_url, citation_pdf_urls or controls')
    sub=parsers['attach'];sub.add_argument('id');sub.add_argument('--file',required=True);sub.add_argument('--trusted-source',help='Stable HTTPS URL of the entitled source; explicit agent attestation');sub.add_argument('--reason')
    sub=parsers['validate'];sub.add_argument('ids',nargs='*');sub.add_argument('--file');sub.add_argument('--citation',help='Citation JSON object/file, needed with --file unless integrity-only');sub.add_argument('--integrity-only',action='store_true')
    sub=parsers['export'];sub.add_argument('--to',choices=['jsonl','ris','csv'],default='jsonl');sub.add_argument('--out',help='New output file, otherwise exported content goes to stdout')
    parsers['details'].add_argument('id')
    return p


def rows_export(rows,kind):
    from net import redact_for_output
    rows=redact_for_output(rows)
    if kind=='jsonl':
        return ''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows)
    if kind=='csv':
        fields=sorted({key for row in rows for key in row})
        out=io.StringIO();writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})
        return out.getvalue()
    chunks=[]
    for row in rows:
        tags=[('TY','CHAP' if row.get('item_type')=='chapter' else 'BOOK' if row.get('item_type')=='book' else 'JOUR'),('ID',row['id']),('TI',row.get('title'))]
        tags += [('AU',a) for a in row.get('authors',[])]
        tags += [(tag,row.get(key)) for tag,key in [('PY','year'),('DO','doi'),('SN','isbn'),('ET','edition'),('T2','container_title')]]
        if row.get('pages'):
            bounds=str(row['pages']).split('-',1);tags.append(('SP',bounds[0]));tags += [('EP',bounds[1])] if len(bounds)>1 else []
        tags += [('UR',u) for u in row.get('candidate_urls',[])]
        exchange = {k:v for k,v in row.items() if k not in {
            'id','request_id','title','authors','year','doi','isbn','edition','pages','container_title','candidate_urls',
            'full_text_status','latest_attempt','ris_fields'}}
        exchange['item_type'] = row.get('item_type')
        tags.append(('N1','literature-context:'+json.dumps(exchange,ensure_ascii=False,separators=(',',':'))))
        tags += [('N1',note) for note in (row.get('ris_fields') or {}).get('N1',[])]
        tags.append(('ER',''))
        chunks.append('\n'.join(f'{tag}  - {str(value).replace(chr(10)," ")}' for tag,value in tags if value is not None)+'\n\n')
    return ''.join(chunks)


def runtime_checks():
    """The doctor.data facts, probed dynamically: interpreter, each dependency, SQLite, credential mode."""
    import acquisition as acq
    import institutional
    return {'python':{'version':sys.version.split()[0],'supported':sys.version_info>=(3,11)},
            'requests':{'available':importlib.util.find_spec('requests') is not None},
            'pypdf':{'available':acq.PdfReader is not None},
            'sqlite':{'version':sqlite3.sqlite_version},
            'credential_injection':{'mode':'environment','optional':True,'secrets_read':False},
            'institutional_adapter':institutional.institution_adapter_status()}


def dependency_errors(checks):
    """One dependency_missing error per unmet runtime requirement, each naming its remedy."""
    errors=[]
    if not checks['python']['supported']:
        errors.append({'code':'dependency_missing',
                       'message':f"Python {checks['python']['version']} is running; Python 3.11 or newer is required",
                       'next_action':'Run through uv, which selects a matching interpreter, or activate a Python 3.11+ virtual environment'})
    for name in ('requests','pypdf'):
        if not checks[name]['available']:
            errors.append({'code':'dependency_missing','message':f'{name} is not importable; {name} is required',
                           'next_action':DEPENDENCY_REMEDY})
    return errors


def execute(args):
    import acquisition as acq
    import institutional
    import search
    import workflows as w
    from net import file_sha256
    from store import Error,Project,now,writer_lock
    command=args.command
    if args.format == 'paths' and command != 'files':
        raise Error('Only files supports --format paths', 2, 'invalid_input')
    if command in {'acquire','attach','validate'} and acq.PdfReader is None:
        raise Error('pypdf is required for validate, attach and acquire; run through uv or install scripts/literature/requirements.txt into the active virtual environment',4,'dependency_missing')
    if hasattr(args,'limit') and not 1<=args.limit<=1000:
        raise Error('--limit must be between 1 and 1000')
    if getattr(args,'offset',0)<0:raise Error('--offset must be non-negative')
    if hasattr(args,'timeout') and not 1<=args.timeout<=300:raise Error('--timeout must be between 1 and 300')
    if command=='doctor':
        checks=runtime_checks()
        missing=dependency_errors(checks)
        if missing:
            args._meta['errors']=missing
            return checks,4
        adapter=checks['institutional_adapter']
        if adapter['configured'] and not adapter['valid']:
            args._meta['errors']=[{'code':'invalid_institution_adapter','message':adapter['error'],
                'next_action':'Fix the adapter plugin (contract: references/institutional-access.md) or unset LITERATURE_INSTITUTION_PLUGIN, then rerun doctor'}]
            return checks,1
        return checks,0
    if command=='sources':
        return {'search':[{'id':k,'name':v[0]} for k,v in w.SOURCES.items()],
                'resolve':['OpenAlex','Semantic Scholar','Crossref','ERIC','explicit public PDF','scholarly landing-page metadata'],
                'institutional':institutional.institutional_sources_summary(w.institutional_adapter())},0
    if command=='search':
        sources=list(w.SOURCES) if args.source=='all' else list(dict.fromkeys(args.source.split(',')))
        if not sources or any(s not in w.SOURCES for s in sources):raise Error('Unknown search source; see sources')
        if args.limit>100:raise Error('Search --limit cannot exceed 100 per source')
        if not args.query.strip():raise Error('Search query must not be empty')
    inputs=w.load_input(args.input) if command=='import' else None
    if command=='details':
        if args.dry_run:return {'paper_id':args.id,'network_requested':False},0
        response=search.request_s2(f'{search.S2_BASE_URL}/paper/{args.id}',{'fields':'title,year,abstract,authors,citationCount,venue,externalIds,url,openAccessPdf'},timeout=args.timeout)
        if response.status_code!=200:raise Error(f'Semantic Scholar HTTP {response.status_code}',1,'provider_error')
        return response.json(),0
    if command=='search' and not args.project:
        if args.dry_run:return {'query':args.query,'sources':sources,'network_requested':False},0
        return w.search_records(args.query,sources,args.limit)
    if command=='validate' and args.file:
        if args.integrity_only:
            result=acq.check_pdf_integrity(Path(args.file).expanduser())
            result.update(identity_match=None,identity_status='not_checked',accepted_by=None)
            return result,0 if result['valid'] else 1
        if not args.citation:raise Error('--file requires --citation or --integrity-only')
        citation=acq.load_citation(args.citation)
        result=w.validation(Path(args.file).expanduser(),citation)
        return result,0 if result['accepted'] else 1
    if not args.project:raise Error('This command requires --project DIR')
    root=Path(args.project).expanduser().resolve()
    if not root.is_dir():raise Error(f'Project directory does not exist: {root}. Create it first (mkdir -p), then search or import into it')
    mutates=command in {'import','select','exclude','acquire','attach'} or command=='search'
    if args.dry_run and command in {'search','import'}:
        return {'operation':command,'project':str(root),'input_count':len(inputs) if inputs else None,
                'writes':False,'network_requested':False},0
    with (writer_lock(root) if mutates and not args.dry_run else contextlib.nullcontext()):
        project=Project(root,create=command in {'search','import'},writable=mutates and not args.dry_run)
        try:
            ids=[]
            if hasattr(args,'ids'):
                if args.ids and (getattr(args,'selected',False) or getattr(args,'all',False)):
                    raise Error('Use exact IDs or a selection flag, not both')
                if command in {'select','exclude','resolve','acquire','export'}:
                    ids=project.selected_ids(args.ids,selected=args.selected,all_records=args.all)
                else:
                    ids=list(dict.fromkeys(args.ids))
                    ids=list(dict.fromkeys(project.get(rid)["id"] for rid in ids))
            if hasattr(args,'id'):args.id=project.get(args.id)['id']
            if args.dry_run:
                if command=='attach' and not Path(args.file).expanduser().is_file():raise Error('Attachment file does not exist')
                return {'operation':command,'record_ids':ids or ([args.id] if hasattr(args,'id') else []),'writes':False,'network_requested':False},0
            if command=='search':return w.search_records(args.query,sources,args.limit,project)
            if command=='import':return w.import_records(project,inputs),0
            if command=='show':
                if not ids:
                    where=" WHERE selection='selected'" if args.selected else ''
                    total=project.db.execute('SELECT COUNT(*) FROM records'+where).fetchone()[0]
                    ids=[r['id'] for r in project.rows('SELECT id FROM records'+where+' ORDER BY created_at,id LIMIT ? OFFSET ?',(args.limit,args.offset))]
                    args._meta['page']={'returned':len(ids),'total':total,'offset':args.offset,
                        'selected':project.db.execute("SELECT COUNT(*) FROM records WHERE selection='selected'").fetchone()[0],
                        'next_offset':args.offset+len(ids) if args.offset+len(ids)<total else None}
                return [project.view(rid) for rid in ids],0
            if command in {'select','exclude'}:
                if not args.reason.strip():raise Error('Selection reason must not be empty')
                with project.db:
                    project.db.executemany('UPDATE records SET selection=?,reason=?,updated_at=? WHERE id=?',
                       [('selected' if command=='select' else 'excluded',args.reason,now(),rid) for rid in ids])
                return [project.view(rid) for rid in ids],0
            if command=='similar':
                if not 0<=args.threshold<=1:raise Error('--threshold must be between zero and one')
                return w.similar(project,args.threshold)[args.offset:args.offset+args.limit],0
            if command=='files':
                data=project.file_rows(check=False)
                if args.selected:
                    ids=[r['id'] for r in project.rows("SELECT id FROM records WHERE selection='selected' ORDER BY created_at,id")]
                    data=[r for r in data if r['record_id'] in ids]
                    have={r['record_id'] for r in data}
                    data+=[{'record_id':rid,'path':None,'file_path':None,'exists':False,'availability':'missing'} for rid in ids if rid not in have]
                elif ids:data=[r for r in data if r['record_id'] in ids]
                total=len(data);data=data[args.offset:args.offset+args.limit]
                for row in data:
                    if row.get('sha256'):project.check_registered_file(row)
                args._meta['page']={'returned':len(data),'total':total,'offset':args.offset,
                    'next_offset':args.offset+len(data) if args.offset+len(data)<total else None}
                return data,0
            if command=='history':
                table=args.kind; clauses=[];params=[]
                if ids:
                    if table=='searches':raise Error('Search history takes --search-id rather than record IDs')
                    clauses.append('record_id IN ('+','.join('?' for _ in ids)+')');params.extend(ids)
                if args.search_id:
                    if table=='attempts':raise Error('--search-id requires --kind searches or hits')
                    clauses.append(('id' if table=='searches' else 'search_id')+'=?');params.append(args.search_id)
                order='started_at DESC' if table!='hits' else 'id DESC'
                data=project.rows('SELECT * FROM '+table+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY '+order+' LIMIT ? OFFSET ?',(*params,args.limit,args.offset))
                for row in data:
                    for key in ('details','filters','providers','metadata'):
                        if key in row:row[key]=json.loads(row[key])
                    if table=='searches':
                        row['raw_hits'],row['unique_records']=project.db.execute('SELECT COUNT(*),COUNT(DISTINCT record_id) FROM hits WHERE search_id=?',(row['id'],)).fetchone()
                return data,0
            if command=='resolve':
                data=[];codes=[]
                for rid in ids:
                    result,code=w.resolve(project.get(rid),args.timeout);data.append(result);codes.append(code)
                return data,1 if 1 in codes else 4 if 4 in codes else 0
            if command=='acquire':
                results,code=w.acquire(project,ids,timeout=args.timeout,refresh=args.refresh)
                summary=w.summarize_acquire(project,results)
                if code:
                    have,total=summary['available'],summary['total']
                    args._meta['errors']=[{'code':'integrity_blocked' if code==3 else 'needs_action' if code==4 else 'partial_failure',
                        'message':f'{have} of {total} selected records have usable full text'+('; the exit code reflects provider or attempt failures only' if have==total else ''),
                        'next_action':summary['next']}]
                return summary,code
            if command=='access':
                page=json.loads(Path(args.page).read_text()) if args.page else None
                if page is not None and not isinstance(page,dict):raise Error('Page evidence must be a JSON object')
                return w.access(project.get(args.id),page),0
            if command=='attach':
                w.recover(project)
                return w.attach(project,args.id,args.file,trusted_source=args.trusted_source,reason=args.reason)
            if command=='validate':
                data=[]
                rows=project.file_rows(check=False)
                if ids:rows=[r for r in rows if r['record_id'] in ids]
                if not rows:raise Error('No registered files to validate')
                for row in rows:
                    path=project.file_path(row['path']);saved=row['validation']
                    unchanged=path.is_file() and file_sha256(path)==row['sha256']
                    trusted=row['accepted_by']=='trusted_source' and unchanged
                    result=w.validation(path,project.get(row['record_id']),saved.get('source_url') if trusted else None,saved.get('acceptance_reason') if trusted else None)
                    result['original_hash_matches']=result.get('sha256')==row['sha256']
                    data.append({'record_id':row['record_id'],'file_path':str(path),'validation':result})
                return data,0 if all(r['validation']['accepted'] for r in data) else 1
            if command=='export':
                text=rows_export([project.view(rid) for rid in ids],args.to)
                if args.out:
                    target=Path(args.out).expanduser()
                    with target.open('x',encoding='utf-8',newline='') as handle:handle.write(text)
                    return {'file_path':str(target.resolve()),'records':len(ids),'format':args.to},0
                print(text,end='')
                return None,None
        finally:
            project.close()
    raise Error('Unimplemented command',1,'internal_error')


def captured(buf):
    lines=dict.fromkeys(line.strip()[:300] for line in buf.getvalue().splitlines() if line.strip())
    return list(lines)[:10]


def main(argv=None):
    args=None;buf=io.StringIO()
    try:
        args=build_parser().parse_args(argv)
        args._meta={}
        with contextlib.redirect_stderr(buf):
            data,code=execute(args)
        if code is not None:emit(args.command,data,code=code,output=args.format,meta={**args._meta,'warnings':captured(buf)})
        elif buf.getvalue():print(buf.getvalue(),end='',file=sys.stderr)
        return code or 0
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        emit(getattr(args,'command',None),code=130,errors=[{'code':'interrupted','message':'Interrupted; rerun the same explicit acquisition selection to recover'}],meta={'warnings':captured(buf)});return 130
    except Exception as exc:
        from store import Error
        # Every message below is sanitized by emit's redact_for_output before it is printed.
        if isinstance(exc,Error):code,kind,message=exc.code,exc.kind,str(exc)
        elif isinstance(exc,sqlite3.DatabaseError):
            detail=str(exc)
            if 'locked' in detail.lower() or 'busy' in detail.lower():
                code,kind,message=75,'lock_busy','Project database is busy with another writer; rerun the same command'
            else:
                code,kind,message=3,'database_error',f'Database error: {detail[:200]}'
        elif isinstance(exc,(OSError,ValueError)):code,kind,message=2,'input_or_io_error',str(exc)
        else:code,kind,message=1,'internal_error',f'Operation failed ({type(exc).__name__}: {str(exc)[:200]})'
        emit(getattr(args,'command',None),code=code,errors=[{'code':kind,'message':message}],meta={'warnings':captured(buf)});return code


def help_requested(argv):
    """True when ``-h``/``--help`` is an option token, i.e. anything before a bare ``--``.

    After ``--`` argparse treats it as a positional (a query or record ID), so help is not requested.
    """
    for token in argv:
        if token=='--':return False
        if token in ('-h','--help'):return True
    return False


def command_name(argv):
    """The subcommand argparse would dispatch to, or None.

    Skips option tokens and the values of the global options that take one (``--project DIR``,
    ``--format json``); the first remaining token is the subcommand when it is a known one.
    """
    skip_value=False
    for token in argv:
        if skip_value:skip_value=False;continue
        if token=='--':return None
        if token in _VALUE_OPTIONS:skip_value=True;continue
        if token.startswith('-'):continue
        return token if token in DESCRIPTIONS else None
    return None


if __name__=='__main__':
    # Help stays available without any dependency; every other command needs requests (and pypdf for
    # validate/attach/acquire), so a missing one is reported as a dependency_missing envelope.
    argv=sys.argv[1:]
    if not help_requested(argv) and importlib.util.find_spec('requests') is None:
        missing=[name for name in ('requests','pypdf') if importlib.util.find_spec(name) is None]
        print(json.dumps({'schema_version':1,'command':command_name(argv),'ok':False,
            'data':{'requests':{'available':False},'pypdf':{'available':'pypdf' not in missing}},
            'errors':[{'code':'dependency_missing','message':f'{name} is not importable; {name} is required by every command except --help',
                       'next_action':DEPENDENCY_REMEDY} for name in missing],
            'exit_code':4}))
        raise SystemExit(4)
    raise SystemExit(main())
