"""Run archival I/O in a supervised process, sending only liveness across the pipe."""
import multiprocessing
import os
import threading
import time

from crypto_history import archive
from telemetry import emit


class Progress(dict):
    def __init__(self, sender):
        super().__init__()
        self.sender = sender

    def __setitem__(self,key,value):
        super().__setitem__(key,value)
        self.sender.send(dict(self))


def worker(target, sender):
    if os.getenv('LB_KRAKEN_SHADOW') == '1':
        from validation_feed import watch
        threading.Thread(target=watch,args=(target,),daemon=True).start()
    archive(target,Progress(sender))


def supervise(target,beat):
    ctx = multiprocessing.get_context('spawn')
    while True:
        reader, writer = ctx.Pipe(duplex=False)
        child = ctx.Process(target=worker,args=(target,writer),daemon=True)
        try:
            child.start()
            writer.close()
            last = time.monotonic()
            while child.is_alive() and time.monotonic()-last<300:
                if reader.poll(5):
                    update = reader.recv()
                    last = time.monotonic()
                    beat.update(update)
                    if 'cleanup_error' not in update:
                        beat.pop('cleanup_error',None)
        except (OSError,EOFError,RuntimeError):
            pass
        finally:
            reader.close()
            writer.close()
            if child.pid:
                child.join(5)
                if child.is_alive():
                    child.terminate()
                    child.join(5)
                    if child.is_alive():
                        child.kill()
                        child.join()
        emit('lb_archive_restart',level='warn')
        time.sleep(10)
