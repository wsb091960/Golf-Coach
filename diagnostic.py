import os, uuid, hashlib, json
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

DEV='golf-coach-pr31-r2-dev'
def guard(env):
    if (env.get('RENDER_SERVICE_NAME') != DEV or env.get('R2_DIAGNOSTIC_ENABLED') != '1' or env.get('MEDIA_STORAGE_BACKEND') != 'r2' or env.get('R2_BUCKET') != 'wsbco-golf-videos'):
        raise RuntimeError('Diagnostic disabled or wrong environment')
    if env.get('RENDER_EXTERNAL_HOSTNAME') != DEV+'.onrender.com':
        raise RuntimeError('Wrong development hostname')

def put(url, data):
    if urlsplit(url).scheme != 'https': raise RuntimeError('HTTPS required')
    with urlopen(Request(url,data=data,method='PUT'),timeout=60) as response:
        return response.headers['ETag']

def run(client_factory, env, upload=put):
    guard(env)
    client=client_factory(); bucket=env['R2_BUCKET']
    key='diagnostics/golf-coach-pr31/'+uuid.uuid4().hex+'.bin'
    args=dict(Bucket=bucket,Key=key); uid=None; attempted=False
    result=[]; error=None; cleanup=[]
    chunks=[b'A'*(5*1024*1024),b'B'*1024]
    try:
        attempted=True
        uid=client.create_multipart_upload(**args,ContentType='application/octet-stream')['UploadId']; result.append('init')
        parts=[]
        for n,data in enumerate(chunks,1):
            url=client.generate_presigned_url('upload_part',Params=dict(args,UploadId=uid,PartNumber=n),ExpiresIn=120)
            etag=upload(url,data)
            if not etag: raise RuntimeError('Missing ETag')
            parts.append(dict(PartNumber=n,ETag=etag))
            remote=client.list_parts(**args,UploadId=uid)['Parts']
            if [(p['PartNumber'],p['ETag'],p['Size']) for p in remote] != [(p['PartNumber'],p['ETag'],len(chunks[p['PartNumber']-1])) for p in parts]: raise RuntimeError('Part reconciliation failed')
            result.append('resume' if n==1 else 'second_part')
        client.complete_multipart_upload(**args,UploadId=uid,MultipartUpload={'Parts':parts}); uid=None
        body=client.get_object(**args)['Body']
        try: actual=body.read(len(b''.join(chunks))+1)
        finally: body.close()
        expected=b''.join(chunks)
        if len(actual)!=len(expected) or hashlib.sha256(actual).digest()!=hashlib.sha256(expected).digest(): raise RuntimeError('Integrity mismatch')
        result.append('integrity_readback')
    except Exception as exc: error=type(exc).__name__
    finally:
        if uid:
            try: client.abort_multipart_upload(**args,UploadId=uid)
            except Exception: cleanup.append('abort_unconfirmed')
        if attempted:
            try:
                client.delete_object(**args)
                try: client.head_object(**args)
                except Exception as exc:
                    if str(getattr(exc,'response',{}).get('Error',{}).get('Code')) not in ('404','NoSuchKey','NotFound'): raise
                else: raise RuntimeError('Object remains')
                result.append('deletion')
            except Exception: cleanup.append('delete_unconfirmed')
    return {'passed':error is None and not cleanup,'checks':result,'error_type':error,'cleanup':cleanup}

if __name__=='__main__':
    from app.services.media_storage import r2_client
    try: report=run(r2_client,os.environ)
    except Exception as exc: report={'passed':False,'error_type':type(exc).__name__}
    print(json.dumps(report),flush=True)
    raise SystemExit(0 if report['passed'] else 1)
