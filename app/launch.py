"""The GUI entry point for Folio.exe and the separate test launcher."""
import ctypes, sys, os
from pathlib import Path

def main():
    try:
        import folio
        folio.run(test_profile='--test-profile' in sys.argv,desktop_mode=True,tray='--tray' in sys.argv)
    except Exception as exc:
        # Never put the session URL, email content or a traceback in a dialog.
        code=getattr(exc,'winerror',None) or (exc.args[0][14:] if exc.args and str(exc.args[0]).startswith('Windows error 0x') else None)
        msg=('Folio could not start or lost its desktop window.\n\n'
             'Extract all files and check that Microsoft Edge WebView2 Runtime is installed. '
             'You can also use Start Folio Browser.cmd for the regular profile or Start Folio Browser Test.cmd for testing.\n\n'
             'Details: '+type(exc).__name__+(' ('+str(code)+')' if code else ''))
        ctypes.windll.user32.MessageBoxW(None,msg,'Folio',0x10)

if __name__=='__main__': main()
