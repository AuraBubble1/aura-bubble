"""Tiny TLS TCP forwarder: HTTPS 8443 -> existing FastAPI HTTP 8000.
Only for a private AuraBubble lab network with manually trusted test CA.
"""
import asyncio
import os
import ssl

BASE = os.path.expanduser('~/.config/aurabubble/tls')

async def serve(client_reader,client_writer):
    try:
        backend_reader, backend_writer = await asyncio.open_connection('127.0.0.1',8000)
    except OSError:
        client_writer.close()
        return

    async def pipe(src,dst):
        try:
            while data := await src.read(65536):
                dst.write(data)
                await dst.drain()
        except (ConnectionError,OSError):
            pass
        finally:
            dst.close()

    await asyncio.gather(pipe(client_reader,backend_writer),pipe(backend_reader,client_writer))

async def main():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(os.path.join(BASE,'server.crt'),os.path.join(BASE,'server.key'))
    server = await asyncio.start_server(serve,'0.0.0.0',8443,ssl=ctx)
    async with server:
        await server.serve_forever()

if __name__=='__main__':
    asyncio.run(main())
