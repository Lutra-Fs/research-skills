"""Small operations composed by the CLI; no stage checkpoint engine."""
from pathlib import Path
from difflib import SequenceMatcher
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import asdict

import acquisition as acq
import institutional
import publisher_discovery as publisher
import search
from store import Error, Project, dump, now, uid

SOURCES = {'oa': ('OpenAlex', search.search_oa), 's2': ('Semantic Scholar', search.search_s2),
           'cr': ('Crossref', search.search_cr), 'pm': ('PubMed', search.search_pm),
           'eric': ('ERIC', search.search_eric), 'trove': ('Trove', search.search_trove)}
HIT_FIELDS = {'id','doi','title','year','authors','abstract','citationCount','venue','landing_page_url',
              'pdf_url','full_text_url','oa_status','source','isbn','item_type','pages','container_title'}


SEARCH_CACHE_TTL = 24 * 3600


def _search_cache_path(source, query, limit):
    """Cache file for one provider answer, or None unless LITERATURE_SEARCH_CACHE names a directory."""
    root = os.getenv('LITERATURE_SEARCH_CACHE')
    if not root:
        return None
    key = dump([source, ' '.join(query.lower().split()), limit])
    return Path(root).expanduser() / f'{source}-{hashlib.sha256(key.encode()).hexdigest()[:24]}.json'


def _cached_search(source, query, limit):
    path = _search_cache_path(source, query, limit)
    try:
        if path and time.time() - path.stat().st_mtime < SEARCH_CACHE_TTL:
            return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    return None


def _store_search(source, query, limit, result):
    path = _search_cache_path(source, query, limit)
    if not path:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as handle:
            json.dump(result, handle)
        os.replace(handle.name, path)
    except (OSError, TypeError):
        pass


def search_records(query, sources, limit, project=None):
    if not query.strip():
        raise Error('Search query must not be empty')
    started = now()
    providers, hits = {}, []
    for source in sources:
        result = _cached_search(source, query, limit)
        cached = result is not None
        if not cached:
            try:
                result = SOURCES[source][1](query, limit)
            except Exception as exc:
                result = {'error': f'Provider failed ({type(exc).__name__})', 'data': []}
        data = result.get('data', [])
        if not isinstance(data, list):
            data, result = [], {'error': 'Invalid provider data'}
        if not cached and not result.get('error'):
            _store_search(source, query, limit, result)
        providers[source] = {'status': 'failed' if result.get('error') else 'success',
                             'count': len(data), 'total': result.get('total'), 'error': result.get('error')}
        if cached:
            providers[source]['cached'] = True
        for rank, row in enumerate(data, 1):
            if isinstance(row, dict):
                hits.append((source, rank, {k:v for k,v in row.items() if k in HIT_FIELDS}))
    run_id, ended = uid('search'), now()
    records = []
    if project:
        with project.db:
            project.db.execute('INSERT INTO searches VALUES (?,?,?,?,?,?)',
                               (run_id,query,dump({'limit_per_source':limit}),dump(providers),started,ended))
            ids = []
            for provider, rank, row in hits:
                rid = project.put(row, preserve_id=False)
                project.db.execute('INSERT INTO hits(search_id,record_id,provider,rank,metadata) VALUES (?,?,?,?,?)',
                                   (run_id,rid,provider,rank,dump(row)))
                if rid not in ids:
                    ids.append(rid)
            records = [project.view(rid) for rid in ids]
    else:
        records = [{**row, 'provider': provider, 'rank': rank} for provider,rank,row in hits]
    return {'search_id':run_id if project else None, 'providers':providers, 'raw_hits':len(hits),
            'unique_records':len(records) if project else None, 'records':records}, (1 if any(p['status']=='failed' for p in providers.values()) else 0)


def load_input(path):
    import sys
    if path == '-':
        text = sys.stdin.read()
        suffix = ''
    else:
        p = Path(path).expanduser()
        if not p.is_file():
            raise Error('Input file does not exist')
        if p.suffix.lower() == '.ris':
            rows = acq.parse_ris(p)
            return checked_rows(rows)
        text, suffix = p.read_text(encoding='utf-8-sig'), p.suffix.lower()
    if not text.strip():
        raise Error('Input contains no citations')
    try:
        value = json.loads(text) if suffix != '.jsonl' else [json.loads(line) for line in text.splitlines() if line.strip()]
    except json.JSONDecodeError:
        try:
            value = [json.loads(line) for line in text.splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise Error(f'Invalid JSON input at line {exc.lineno}')
    if isinstance(value, dict):
        value = value.get('data', value)
        if isinstance(value, dict):
            value = value.get('records', [value])
    return checked_rows(value)


def checked_rows(rows):
    if not isinstance(rows, list) or not rows or any(not isinstance(r,dict) for r in rows):
        raise Error('Input must contain one or more citation objects')
    ids = set()
    for row in rows:
        rid = next((str(row[k]) for k in ('id','request_id','canonical_id','candidate_id') if row.get(k)), None)
        if rid in ids:
            raise Error(f'Duplicate input record ID: {rid}')
        if rid:
            ids.add(rid)
        normalized = acq.normalize_citation(row)
        if not (normalized['title'] or normalized['doi'] or normalized['isbn']):
            raise Error('A citation requires a title, DOI, or ISBN')
    return rows


def import_records(project, rows):
    with project.db:
        ids = list(dict.fromkeys(project.put(row) for row in rows))
    return {'imported':len(rows), 'unique_records':len(ids), 'records':[project.view(rid) for rid in ids]}


def similar(project, threshold):
    records = [project.get(r['id']) for r in project.rows('SELECT id FROM records ORDER BY id')]
    result = []
    for index, left in enumerate(records):
        for right in records[index+1:]:
            a,b = acq.normalize_text(left['title']), acq.normalize_text(right['title'])
            score = SequenceMatcher(None, a, b).ratio() if a and b else 0
            if score >= threshold:
                result.append({'left_id':left['id'], 'right_id':right['id'], 'similarity':round(score,4),
                               'left_title':left['title'], 'right_title':right['title']})
    return result


def validation(path, citation, trusted_source=None, reason=None):
    if trusted_source:
        if not reason or not institutional._is_syntactically_public_https_url(trusted_source) or institutional._contains_secret_query(trusted_source):
            raise Error('Trusted attachment requires a stable HTTPS source URL and an explicit acceptance reason')
        result = acq.check_pdf_integrity(path)
        result['identity_match'] = None
        result['identity_status'] = 'not_checked'
        result['accepted_by'] = 'trusted_source'
        result['source_url'], result['acceptance_reason'] = trusted_source, reason
        if citation.get('item_type') == 'chapter':
            bounds = acq._expected_page_bounds(citation.get('pages'))
            if not bounds or result.get('page_count') != bounds[1]-bounds[0]+1:
                result['valid'] = False
                result['errors'].append('Trusted chapter attachment must match one explicit inclusive page span')
        result['decision_trace']['accepted_by'] = 'trusted_source' if result['valid'] else None
    else:
        result = acq.validate_pdf(path, citation)
        result['identity_status'] = 'matched' if result['identity_match'] else 'unconfirmed'
        result['accepted_by'] = 'document_identity' if result['identity_match'] else None
    result['accepted'] = bool(result['valid'] and (trusted_source or result['identity_match']))
    return result


def _safe_target(project, citation, sha):
    directory = project.root / 'papers'
    if directory.exists() and (directory.is_symlink() or not directory.is_dir()):
        raise Error('papers must be a real project directory',3,'integrity')
    directory.mkdir(exist_ok=True)
    title = re.sub(r'[^\w.-]+','_',citation.get('title') or 'paper',flags=re.UNICODE).strip('._')[:65] or 'paper'
    token = hashlib.sha256(citation['id'].encode()).hexdigest()[:10]
    return directory / f'{title}-{token}-{sha[:12]}.pdf'


def publish(project, aid, citation, temp, result):
    target = _safe_target(project, citation, result['sha256'])
    # Never replace a same-name local edit, including one at our deterministic name.
    if target.exists() and (target.is_symlink() or acq._file_sha256(target) != result['sha256']):
        target = target.with_name(target.stem + '-' + uid('copy') + '.pdf')
    details = {'target':project.stored_path(target), 'temp':project.stored_path(temp),
               'sha256':result['sha256'], 'validation':result}
    with project.db:
        project.db.execute("UPDATE attempts SET status='prepared', details=? WHERE id=?", (dump(details),aid))
    with temp.open('rb') as handle:
        os.fsync(handle.fileno())
    try:
        os.link(temp,target)
    except FileExistsError:
        if target.is_symlink() or acq._file_sha256(target) != result['sha256']:
            raise Error('Publication target changed; existing file preserved',3,'publication_conflict')
    descriptor = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    _register_prepared(project, aid, citation['id'], details)
    temp.unlink(missing_ok=True)
    return {'record_id':citation['id'],'status':'downloaded_valid','file_path':str(target),'validation':result}


def _register_prepared(project, aid, rid, details):
    result = details['validation']
    with project.db:
        project.db.execute('INSERT OR IGNORE INTO files VALUES (?,?,?,?,?,?,?,?,?)',
                           (uid('file'),rid,details['target'],details['sha256'],result['size_bytes'],result['accepted_by'],dump(result),aid,now()))
        project.db.execute("UPDATE attempts SET status='downloaded_valid', ended_at=?, details=? WHERE id=?",(now(),dump(details),aid))


def recover(project):
    for row in project.rows("SELECT * FROM attempts WHERE ended_at IS NULL"):
        details = json.loads(row['details'])
        if row['status'] == 'prepared':
            target, temp = project.file_path(details['target']), project.file_path(details['temp'])
            for path in (target, temp):
                if not path.resolve().is_relative_to(project.root) or path.is_symlink():
                    raise Error('Unsafe recovery path',3,'integrity')
            if target.is_file() and acq._file_sha256(target) == details['sha256']:
                _register_prepared(project,row['id'],row['record_id'],details)
                temp.unlink(missing_ok=True)
                continue
            if temp.is_file() and acq._file_sha256(temp) == details['sha256']:
                publish(project,row['id'],project.get(row['record_id']),temp,details['validation'])
                continue
        project.finish(row['id'],'interrupted',{'error':'Previous attempt interrupted before a recoverable publication',**details})


def attach(project, rid, path, *, trusted_source=None, reason=None):
    citation = project.get(rid)
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise Error('Attachment file does not exist')
    aid = project.start(rid,'attach',{'source':trusted_source})
    result = validation(path,citation,trusted_source,reason)
    if not result['accepted']:
        project.finish(aid,'invalid_response',{'validation':result})
        return {'record_id':rid,'status':'invalid_response','validation':result},1
    staging = project.root / '.literature-staging'
    if staging.is_symlink():
        raise Error('Unsafe staging path',3,'integrity')
    staging.mkdir(exist_ok=True)
    fd,name = tempfile.mkstemp(dir=staging,suffix='.pdf.part')
    os.close(fd)
    temp = Path(name)
    shutil.copyfile(path,temp)
    # A file edited while being attached cannot inherit the earlier validation.
    if acq._file_sha256(temp) != result['sha256']:
        temp.unlink()
        project.finish(aid,'failed',{'error':'Source changed while attaching'})
        raise Error('Source changed while attaching',1,'source_changed')
    return publish(project,aid,citation,temp,result),0


def institutional_adapter():
    """The configured institutional adapter (None when unconfigured); a broken configured plugin fails loud."""
    try:
        return institutional.load_institution_adapter()
    except institutional.InstitutionAdapterError as exc:
        raise Error(f'Configured institutional adapter is invalid: {exc}',1,'invalid_institution_adapter') from exc


def resolve(citation, timeout):
    # Fail loud on a broken plugin and merge its browser hints before any network call.
    institutional_adapter()
    result = acq.resolve_citation(citation,timeout=timeout)
    failed = any(a.get('error') or a.get('status')=='failed' for a in result.get('attempts',[]))
    code = 1 if failed else 0 if result['status'] in ('resolved','existing') else 4
    return result,code


def acquire(project, ids, *, timeout=30, refresh=False):
    recover(project)
    results, codes = [], []
    staging = project.root / '.literature-staging'
    if staging.is_symlink():
        raise Error('Unsafe staging path',3,'integrity')
    for rid in ids:
        citation = project.get(rid)
        registered = project.file_rows(rid)
        existing = [item for item in registered if item['availability'] == 'available']
        if existing and not refresh:
            results.append({'record_id':rid,'status':'existing','files':existing})
            continue
        changed = [item for item in registered if item['exists'] and item['availability'] != 'available']
        if changed and not refresh:
            results.append({'record_id':rid,'status':'existing_unverified','files':changed,
                            'next_action':'Inspect/validate the preserved local file; attach a verified replacement, or explicitly use --refresh to acquire a separate copy.'})
            codes.append(3)
            continue
        aid = project.start(rid,'acquire')
        resolved, resolve_code = resolve(citation,timeout)
        if resolved['status'] != 'resolved':
            project.finish(aid,resolved['status'],resolved)
            results.append({'record_id':rid,**resolved})
            codes.append(resolve_code)
            continue
        urls = list(dict.fromkeys([resolved['pdf_url']] + resolved.get('alternate_pdf_urls',[])))
        outcomes=[]
        staging.mkdir(exist_ok=True)
        success=False
        for url in urls:
            temp, outcome = acq._download_to_temp(url,staging,timeout)
            outcomes.append(outcome)
            if not temp:
                continue
            checked = validation(temp,citation)
            outcome['validation'] = checked
            if not checked['accepted']:
                temp.unlink(missing_ok=True)
                continue
            checked['source_url'] = acq._redact_url(url)
            result = publish(project,aid,citation,temp,checked)
            result['resolution'] = resolved
            result['download_attempts'] = outcomes
            # Keep both lookup and actual selected candidate provenance in the final attempt.
            current = json.loads(project.rows('SELECT details FROM attempts WHERE id=?',(aid,))[0]['details'])
            current.update({'resolution':resolved,'download_attempts':outcomes})
            project.finish(aid,'downloaded_valid',current)
            results.append(result)
            codes.append(1 if resolve_code==1 else 0)
            success=True
            break
        if not success:
            auth = any(o.get('error')=='authentication required' for o in outcomes)
            status = 'authentication_required' if auth else 'failed'
            details = {'record_id':rid,'status':status,'resolution':resolved,'download_attempts':outcomes}
            project.finish(aid,status,details)
            results.append(details)
            codes.append(4 if auth else 1)
    return results, (1 if 1 in codes else 3 if 3 in codes else 4 if 4 in codes else 0)


def summarize_acquire(project, results):
    """Compact acquire output: full text truth comes from registered files on disk, not status labels."""
    records = []
    for item in results:
        rid = item['record_id']
        files = project.file_rows(rid)
        good = [f for f in files if f['availability'] == 'available']
        state = 'available' if good else next((s for s in ('unverified', 'invalid') if any(f['availability'] == s for f in files)), 'missing')
        row = {'record_id': rid, 'status': item.get('status'), 'full_text': state, 'file_path': good[0]['file_path'] if good else None}
        if not good:
            errors = [o.get('error') for o in item.get('download_attempts', []) if o.get('error')]
            row['why'] = '; '.join(dict.fromkeys(errors))[:200] or item.get('error')
            row['next'] = item.get('next_action') or ('Look for another lawful copy (OA repository or publisher page; resolve/access), '
                                                      'attach it with --trusted-source, otherwise treat as abstract-only')
        records.append(row)
    available = sum(r['full_text'] == 'available' for r in records)
    missing = [r['record_id'] for r in records if r['full_text'] != 'available']
    return {'total': len(records), 'available': available, 'missing': len(missing), 'missing_ids': missing, 'records': records,
            'next': 'All selected records have usable full text' if not missing else
                    'Swap, downgrade or mark as background the records in missing_ids; full attempt detail: history --kind attempts'}


def access(citation, page=None):
    adapter=institutional_adapter()
    result={'record_id':citation.get('id'), 'status':'needs_action', 'entry_url':None, 'recorded_url':None, 'candidate_urls':[]}
    if adapter is None:
        # Fail-closed: no entitled entry point can be built without an adapter plugin.
        result['institutional_adapter']={'configured':False}
        result['next_action']=('No institutional adapter is configured, so no entitled entry URL can be built. '
            f'Set {institutional.PLUGIN_ENV_VAR} to an adapter plugin (contract: references/institutional-access.md) '
            f'or create {institutional.DEFAULT_ADAPTER_PATH}, confirm with doctor, then rerun access; '
            'meanwhile register any PDF the user supplies with attach.')
    else:
        entry = institutional.authenticated_entry_urls(doi=citation.get('doi'),isbn=citation.get('isbn'),title=citation.get('title'))
        result['entry_url']=entry['runtime_url'] if entry else None
        result['recorded_url']=entry['recorded_url'] if entry else None
        result['institutional_adapter']={'configured':True,'id':adapter.id,'login_skill':adapter.login_skill}
        sign_in=(f'Run the {adapter.login_skill} skill to ensure a signed-in browser session, then '
                 if adapter.login_skill else 'Have the user sign in to the institution in the browser, then ')
        result['next_action']=(sign_in+'navigate an entitled institution/publisher page; attach the downloaded PDF with source evidence.')
    for url in citation.get('candidate_urls',[]):
        if institutional.is_authenticated_landing_url(url):
            result['candidate_urls'].append(url)
    if page:
        evidence = publisher.PageEvidence.from_mapping(page,citation_doi=citation.get('doi') or '')
        candidates = publisher.discover_generic_pdf_candidates(evidence)
        result['page_url'] = page.get('page_url')
        result['candidates'] = [{**item.to_manifest(),'url':item.runtime_url} for item in candidates]
        # Exact provider controls remain available alongside explicit scholarly metadata.
        controls=[]
        for value in page.get('controls',[]):
            control = institutional.LandingDownloadControl(token='',href=value.get('href'),expected_filename=None,
                          kind='pdf',label=value.get('label'),page_url=page.get('page_url'),citation_doi=citation.get('doi'))
            if institutional.is_supported_authenticated_provider_pdf(control,citation=citation):
                controls.append({'url':control.href,'source_signal':'supported_provider_control'})
        result['candidates'].extend(controls)
    return result
