"""Launch Construction Reality Reference Manager as a local Windows web-app window."""
import argparse, os, shutil, subprocess, sys, time, webbrowser
from pathlib import Path
from crrm.server import serve
from crrm import VERSION


def choose_data_dir(custom=None):
    app_folder = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    # Same persistent location as the native launcher; do not choose the ZIP folder.
    if os.name == 'nt':
        base = Path(os.getenv('LOCALAPPDATA') or (Path.home() / 'AppData' / 'Local'))
    else:
        base = Path(os.getenv('XDG_DATA_HOME') or (Path.home() / '.local' / 'share'))
    candidate = Path(custom or os.getenv('CRRM_DATA_DIR') or base/'ConstructionRealityReferenceManager'/'Research Library').expanduser().resolve()
    # Defense in depth: don't put application data inside the existing game project.
    # We do not inspect or access that folder, just reject a matching path string.
    if os.name == 'nt':
        from pathlib import PureWindowsPath
        full = str(PureWindowsPath(candidate)).replace('/', '\\').rstrip('\\').casefold()
        game = 'c:\\unrealprojects\\poolconstructionsimulator'
        if full == game or full.startswith(game+'\\'):
            raise ValueError('Research Library must not be inside the Unreal Engine game project')
    return candidate


def open_app(url):
    if os.name=='nt':
        roots=[os.environ.get('PROGRAMFILES(X86)',''),os.environ.get('PROGRAMFILES',''),os.environ.get('LOCALAPPDATA','')]
        for root in roots:
            if not root:continue
            for suffix in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
                candidate=Path(root)/suffix
                if candidate.is_file():
                    try:
                        subprocess.Popen([str(candidate),'--app='+url,'--no-first-run'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                        return
                    except OSError:pass
    webbrowser.open(url)


def main(argv=None):
    # PyInstaller's bundled backend also supports the isolated downloader.
    # It does not start a second HTTP server or initialize SQLite.
    arguments = list(argv if argv is not None else sys.argv[1:])
    if '--download-worker' in arguments:
        from crrm.download_worker import main as worker_main
        arguments.remove('--download-worker')
        return worker_main(arguments)
    p=argparse.ArgumentParser(description=f'Construction Reality Reference Manager v{VERSION}')
    p.add_argument('--data-dir',help='Use a custom research library folder')
    p.add_argument('--port',type=int,default=0,help='Local port; 0 chooses a free port')
    p.add_argument('--no-browser',action='store_true',help='Keep server running without opening a window')
    args=p.parse_args(argv)
    try:server=serve(choose_data_dir(args.data_dir),port=args.port)
    except Exception as e:
        print('Could not initialize research library:',e,file=sys.stderr);return 1
    # Existing personal photos from older versions remain in the library unchanged;
    # this video-focused release neither imports nor deletes photographs.
    url=f'http://127.0.0.1:{server.server_port}/'
    print('='*65)
    print(' Construction Reality Reference Manager',VERSION)
    print(' App URL:',url)
    print(' Library:',server.store.root)
    print(' FFmpeg:',bool(shutil.which('ffmpeg')),'(optional for automatic thumbnails)')
    print(' Local-only mode | Close desktop app window to stop' if os.environ.get('CRRM_DESKTOP_SHUTDOWN_SECRET') else ' Local-only mode | Close terminal or press Ctrl+C to stop')
    print('='*65,flush=True)
    if not args.no_browser:
        import threading
        threading.Timer(0.55,lambda:open_app(url)).start()
    try:server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:pass
    finally:
        server.shutdown();server.server_close();server.pool.shutdown(wait=False,cancel_futures=True)
        print('Research Manager stopped.')
    return 0

if __name__=='__main__':raise SystemExit(main())
