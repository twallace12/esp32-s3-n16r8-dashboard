#!/usr/bin/env python3
"""Deploy a file to a MicroPython board over the serial REPL, with
verification. Stock MicroPython builds lack base64 and the friendly REPL
can corrupt very long lines, so we write in small chunks and verify
length + byte-sum on the board afterwards.

Usage:
    python3 tools/deploy.py PORT LOCALFILE [REMOTE_NAME]

Example:
    python3 tools/deploy.py /dev/ttyACM1 diag_server.py
"""
import serial
import sys
import time

CHUNK = 200          # bytes per write command; keep lines short
BAUD = 115200


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    port, local = sys.argv[1], sys.argv[2]
    remote = sys.argv[3] if len(sys.argv) > 3 else local.split('/')[-1]

    src = open(local, 'rb').read().decode()
    expect_len = len(src.encode())
    expect_sum = sum(src.encode())

    s = serial.Serial(port, BAUD, timeout=0.5)
    s.write(b'\x03\x03')            # make sure we're at the REPL prompt
    time.sleep(0.5)
    s.read(8000)
    s.reset_input_buffer()

    def run(cmd, wait=0.15):
        s.write(cmd.encode() + b'\r\n')
        time.sleep(wait)
        return s.read(8000).decode('utf-8', 'replace')

    run("import os", 0.3)
    run("os.remove('%s') if '%s' in os.listdir() else None" % (remote, remote), 0.5)
    run("f = open('%s','w')" % remote, 0.3)

    for i in range(0, len(src), CHUNK):
        out = run("f.write(%s)" % repr(src[i:i + CHUNK]))
        if 'Traceback' in out:
            print('write failed at offset', i)
            print(out)
            sys.exit(1)
    run("f.close()", 0.5)

    out = run("d = open('%s','rb').read(); print(len(d), sum(d))" % remote, 2)
    ok = str(expect_len) in out and str(expect_sum) in out
    print('board reports :', out.strip().splitlines()[-1] if out.strip() else '(none)')
    print('expected      :', expect_len, expect_sum)
    print('OK' if ok else 'MISMATCH — do not use this file on the board')
    s.close()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()