#!/usr/bin/env python3
'''Stand-in for the ``adb`` binary, used by test_android_backend.py.

It answers the few commands the Android backend sends. The fake "scrcpy server" started by
``adb shell CLASSPATH=...`` listens on the port handed out by ``adb forward``, sends the
connection byte and appends every control message it receives to ``$FAKE_ADB_DIR/control.bin``.
'''
import os
import socket
import struct
import sys
from pathlib import Path

STATE = Path(os.environ['FAKE_ADB_DIR'])
(WIDTH, HEIGHT) = (1920, 1080)


def main():
    args = sys.argv[1:]
    if args[:1] == ['-s']:
        args = args[2:]
    with open(STATE / 'calls.log', 'a') as log:
        log.write(' '.join(args) + '\n')
    out = sys.stdout.buffer
    if args[0] == 'devices':
        out.write(b'List of devices attached\nemulator-5554          device product:sdk model:Pixel_Test device:emu transport_id:1\nR58M000000             unauthorized transport_id:2\n\n')
    elif args[0] == 'exec-out':
        pixels = bytes([10, 20, 30, 255]) * (WIDTH * HEIGHT)
        out.write(struct.pack('<IIII', WIDTH, HEIGHT, 1, 0) + pixels)
    elif args[0] == 'push':
        (STATE / 'pushed').write_text(args[2])
    elif args[0] == 'forward' and args[1] == '--remove':
        pass
    elif args[0] == 'forward':
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        listener.close()
        (STATE / 'port').write_text(str(port))
        out.write(f'{port}\n'.encode())
    elif args[0] == 'shell' and 'com.genymobile.scrcpy.Server' in args[1]:
        (STATE / 'server_command').write_text(args[1])
        server = socket.socket()
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(('127.0.0.1', int((STATE / 'port').read_text())))
        server.listen(1)
        print('[server] INFO: Device: fake', flush = True)
        (conn, _) = server.accept()
        conn.sendall(b'\x00')
        with open(STATE / 'control.bin', 'ab') as sink:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                sink.write(data)
                sink.flush()
    elif args[0] == 'shell' and args[1] == 'wm size':
        override = STATE / 'override'
        out.write(b'Physical size: 1080x2400\n')
        if override.exists():
            out.write(f'Override size: {override.read_text()}\n'.encode())
    elif args[0] == 'shell' and args[1] == 'wm size reset':
        (STATE / 'override').unlink(missing_ok = True)
    elif args[0] == 'shell' and args[1].startswith('wm size '):
        (STATE / 'override').write_text(args[1].split()[-1])
    else:
        sys.stderr.write(f'fake adb: unsupported {args}\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
