import asyncio

from pysaic.use_cases.local_server import close_server


def test_server_closes_while_game_is_still_connected():
    async def scenario():
        connected = asyncio.Event()

        class GameConnection(asyncio.Protocol):
            def connection_made(self, transport):
                connected.set()

        server = await asyncio.get_running_loop().create_server(
            GameConnection, "127.0.0.1", 0
        )
        port = server.sockets[0].getsockname()[1]
        game_reader, game_writer = await asyncio.open_connection(
            "127.0.0.1", port
        )
        await connected.wait()

        await asyncio.wait_for(close_server(server), timeout=2)

        assert await asyncio.wait_for(game_reader.read(), timeout=2) == b""
        game_writer.close()

    asyncio.run(scenario())
