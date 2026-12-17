"""The tray launcher holds stdin open. EOF also requests a clean shutdown."""
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import socket
import sys
import threading

base=Path(os.environ["LOCALAPPDATA"])/"broVMS"
base.mkdir(parents=True,exist_ok=True)
logging.basicConfig(handlers=[RotatingFileHandler(base/"server.log",maxBytes=1048576,backupCount=2,encoding="utf8")],
                    level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")


def main():
    import uvicorn
    from ai.main import app
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8787,access_log=False,
                                         log_config=None,timeout_graceful_shutdown=12))
    def wait():
        sys.stdin.buffer.readline()
        server.should_exit=True
    threading.Thread(target=wait,daemon=True).start()
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        sock.bind(("127.0.0.1",8787))
        sock.listen(128)
        import asyncio
        async def run():
            task=asyncio.create_task(server.serve(sockets=[sock]))
            while not task.done() and not server.started:
                await asyncio.sleep(.05)
            if server.started:
                print("READY",flush=True)
            await task
        asyncio.run(run())


if __name__=="__main__":
    try:
        main()
    except Exception:
        logging.exception("broVMS startup or runtime failure")
        sys.exit(1)
