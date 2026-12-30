"""One-click CRRM updates via a dedicated, pinned GitHub Releases channel.

GitHub currently needs a standalone CRRM repository and published releases.
Never claim 'up to date' on a 404/network failure. The official release asset
must carry GitHub's SHA-256 digest, and the existing manifest validator must
independently verify every included application file before staging.

No arbitrary URL input is accepted from the web UI. No Unreal or research
library files are replaced. Downloads take place off the HTTP request thread.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import build_opener, HTTPRedirectHandler, Request

from .updater import MAX_ARCHIVE, stage_archive, version_tuple, UpdateError, pending_path

OFFICIAL_OWNER = 'CLoos2332'
OFFICIAL_REPO = 'ConstructionRealityReferenceManager'
RELEASE_API = f'https://api.github.com/repos/{OFFICIAL_OWNER}/{OFFICIAL_REPO}/releases/latest'
UPDATE_AGENT = 'ConstructionRealityReferenceManager-Updater/0.4.3'
ASSET_PATTERN = re.compile(r'^ConstructionRealityReferenceManager_v([0-9]+\.[0-9]+\.[0-9]+)_Windows_Desktop\.zip$')
DIGEST_PATTERN = re.compile(r'^sha256:([a-f0-9]{64})$')
REDIRECT_HOSTS = {'github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}

class ChannelUnavailable(UpdateError):
    """Release channel absent or not yet published; cannot claim latest."""

class StrictReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlparse(newurl)
        if u.scheme != 'https' or u.hostname not in REDIRECT_HOSTS:
            raise UpdateError('Official update redirected outside trusted GitHub download hosts')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

_OPEN = build_opener(StrictReleaseRedirect())

def _open(url, *, api=False):
    req=Request(url,headers={
        'User-Agent':UPDATE_AGENT,
        'Accept':'application/vnd.github+json' if api else 'application/octet-stream',
        'X-GitHub-Api-Version':'2022-11-28' if api else '2022-11-28',
    })
    return _OPEN.open(req,timeout=15 if api else 30)


def parse_release(data, current_version):
    if not isinstance(data,dict) or data.get('draft') or data.get('prerelease'):
        raise ChannelUnavailable('The official channel has no published stable release')
    tag=data.get('tag_name','')
    if not isinstance(tag,str) or not tag.startswith('v'):
        raise UpdateError('The official release version is invalid')
    version=tag[1:]
    if version_tuple(version)<=version_tuple(current_version):
        return None
    expected_name=f'ConstructionRealityReferenceManager_v{version}_Windows_Desktop.zip'
    assets=data.get('assets')
    if not isinstance(assets,list):raise UpdateError('Official release assets are missing')
    matches=[a for a in assets if isinstance(a,dict) and a.get('name')==expected_name]
    if len(matches)!=1:raise UpdateError(f'Official v{version} release is missing its Windows desktop package')
    asset=matches[0]
    digest=asset.get('digest')
    m=DIGEST_PATTERN.fullmatch(digest) if isinstance(digest,str) else None
    if not m:raise UpdateError('Release asset has no verified SHA-256 digest; refusing unverified update')
    size=asset.get('size')
    if type(size) is not int or size<=0 or size>MAX_ARCHIVE:
        raise UpdateError('Official release asset has an invalid size')
    link=asset.get('browser_download_url')
    expected=f'https://github.com/{OFFICIAL_OWNER}/{OFFICIAL_REPO}/releases/download/{tag}/{expected_name}'
    if link!=expected:
        raise UpdateError('Official release URL did not match the pinned project and version')
    if asset.get('state') not in (None,'uploaded'):
        raise UpdateError('Official release asset is not fully uploaded')
    return {'version':version,'sha256':m.group(1),'size':size,'url':link,'name':expected_name}


class AutoUpdater:
    def __init__(self, library, current_version, backup_callback, *, release_fetch=None, download_open=None):
        self.library=Path(library)
        self.current_version=current_version
        self.backup_callback=backup_callback
        self._fetch=release_fetch or self._fetch_release
        self._download_open=download_open or (lambda url:_open(url))
        self._lock=threading.Lock()
        self._running=False
        self._thread=None
        self._state={'state':'idle','progress':0,'message':'Ready to check for updates',
                     'online_check_available':False,'source':'GitHub Releases (dedicated CRRM project)',
                     'latest_version':None}

    def snapshot(self):
        with self._lock:return dict(self._state)

    def _set(self, **changes):
        with self._lock:self._state.update(changes)

    @staticmethod
    def _fetch_release():
        try:
            with _open(RELEASE_API,api=True) as response:
                raw=response.read(1024*1024+1)
                if len(raw)>1024*1024:raise UpdateError('Official release response is too large')
                return json.loads(raw.decode('utf-8'))
        except HTTPError as exc:
            if exc.code==404:
                raise ChannelUnavailable('Automatic updates are not available yet: no dedicated official CRRM GitHub release has been published') from exc
            if exc.code in (403,429):
                raise ChannelUnavailable('GitHub release checking is temporarily rate-limited; try again later') from exc
            raise ChannelUnavailable(f'GitHub release server returned HTTP {exc.code}') from exc
        except (URLError,TimeoutError,OSError) as exc:
            raise ChannelUnavailable('Could not connect to the official release service. Check your internet connection.') from exc
        except (ValueError,UnicodeError) as exc:
            raise ChannelUnavailable('GitHub returned an unreadable release response') from exc

    def start(self):
        with self._lock:
            if self._running:return dict(self._state)
            if pending_path(self.library).exists():
                self._state={'state':'ready','progress':100,'message':'A verified update is already staged for installation',
                             'source':'GitHub Releases (dedicated CRRM project)','online_check_available':True,
                             'latest_version':None}
                return dict(self._state)
            self._running=True
            self._state={'state':'checking','progress':0,'message':'Checking the official release channel…',
                         'source':'GitHub Releases (dedicated CRRM project)','online_check_available':False,
                         'latest_version':None}
            self._thread=threading.Thread(target=self._run,daemon=True,name='crrm-auto-update')
            self._thread.start()
            return dict(self._state)

    def _run(self):
        updates=self.library/'updates'
        temp=None
        try:
            release=parse_release(self._fetch(),self.current_version)
            if release is None:
                self._set(state='current',progress=100,message=f'You have the latest published version (v{self.current_version}).',
                          online_check_available=True,latest_version=self.current_version)
                return
            self._set(state='downloading',progress=0,message='Downloading verified update…',online_check_available=True,
                      latest_version=release['version'])
            updates.mkdir(parents=True,exist_ok=True)
            temp=updates/f'auto-download-{uuid.uuid4().hex}.part'
            total=0
            digest=hashlib.sha256()
            with self._download_open(release['url']) as source, temp.open('xb') as dest:
                while True:
                    chunk=source.read(min(256*1024,release['size']-total+1))
                    if not chunk:break
                    total+=len(chunk)
                    if total>release['size'] or total>MAX_ARCHIVE:raise UpdateError('Downloaded update exceeded the official release size')
                    dest.write(chunk)
                    digest.update(chunk)
                    self._set(progress=min(99,int(total/release['size']*100)))
            if total!=release['size']:
                raise UpdateError('Update download was incomplete; no files were changed')
            if digest.hexdigest()!=release['sha256']:
                raise UpdateError('Update download checksum mismatch; no files were changed')
            self._set(state='verifying',progress=99,message='Verifying update files and backing up research database…')
            with temp.open('rb') as data:
                # A verified, validated archive is staged in the permanent
                # data folder. The native helper will independently recheck it.
                staged=stage_archive(data,total,self.library,self.current_version)
            try:
                self.backup_callback()
            except Exception as exc:
                pending_path(self.library).unlink(missing_ok=True)
                raise UpdateError('Could not back up the research database; update cancelled') from exc
            self._set(state='ready',progress=100,latest_version=staged['version'],
                      message=f'v{staged["version"]} verified. Preparing automatic installation…')
        except ChannelUnavailable as exc:
            self._set(state='unavailable',progress=0,message=str(exc),online_check_available=False)
        except Exception as exc:
            self._set(state='error',progress=0,message=str(exc)[:300])
        finally:
            if temp is not None:temp.unlink(missing_ok=True)
            with self._lock:self._running=False
