#!/usr/bin/env python3
"""Exercise the stale-server guard using real loopback requests to port 8778.
Pass the optional path to the previous 1.1.4 script to test the actual old code.
Stop your normal aichat server first. All test archives and tokens are temporary.
"""
import importlib.util
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


app = load('aichat', Path(__file__).resolve().parents[1] / 'aichat.py')
old = load('old_aichat', Path(sys.argv[1])) if len(sys.argv) > 1 else None
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    app.STATE = d / 'private'
    target = d / 'kimi.json'
    token = app.pairing_token()
    if old:
        old.STATE = app.STATE
        server = old.make_server(target, token)
    else:
        # Same status protocol as the previous version, with old version number.
        server = app.make_server(target, token)
    with server:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        original = app.VERSION
        try:
            if old:
                info = app.server_status()
            else:
                # Temporarily spoof the server version at the HTTP response boundary,
                # while leaving the client's version intact.
                handler = server.RequestHandlerClass
                real_reply = handler.reply
                def reply(self, status, data):
                    if data.get('service') == 'aichat' and 'version' in data:
                        data = {**data, 'version': '1.1.4'}
                    return real_reply(self, status, data)
                handler.reply = reply
                info = app.server_status()
            assert info['version'] == '1.1.4' and not info['version_match']
            with patch.object(app, 'download_request', side_effect=AssertionError('unexpected download')):
                from argparse import Namespace
                try:
                    app.run_download(Namespace(archive=target))
                except ValueError as e:
                    assert 'Running server version 1.1.4' in str(e)
                else:
                    raise AssertionError('Old server accepted')
            assert not target.exists()
        finally:
            server.shutdown(); t.join()
    print('PASS: stale server version detected before download request')
    with app.make_server(target, token) as server:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            info = app.require_current_server(target)
            assert info['pid'] == os.getpid() and info['version_match']
            try:
                app.require_current_server(d / 'wrong.json')
            except ValueError as e:
                assert 'archive differs' in str(e)
            else:
                raise AssertionError('Wrong archive accepted')
            try:
                app.serve(target)
            except ValueError as e:
                assert 'already in use' in str(e)
            else:
                raise AssertionError('Duplicate server accepted')
        finally:
            server.shutdown(); t.join()
    print('PASS: current server, PID, archive path, wrong archive and duplicate-server protection')
