import asyncio
import json
import logging
import logging.config
import sys
import traceback
from dataclasses import asdict
from functools import partial
from pprint import pprint

import inject
import yaml
from asyncirc.server import BasicIPServer

from pysaic.config import ColorsConfig, Config
from pysaic.entities import IncomingEvent, IncomingQueue, OutgoingQueue
from pysaic.enums import IrcEvents
from pysaic.history.service import ChatHistory
from pysaic.irc_protocol import PySaicIrcProtocol, create_irc_ssl_context
from pysaic.log.handlers import PySAICIRCLoggingHandler
from pysaic.settings import (
    APP_IDENTITY,
    DEBUG,
    GAMEDATA_PATH,
    HISTORY_DB_PATH,
    PROJECT_PATH,
    THEMES_PATH,
    WORKDIR,
    get_log_config,
)
from pysaic.state import State
from pysaic.tasks.app import update_app
from pysaic.tasks.background import keep_task_reference
from pysaic.tasks.common import close_everything_callback
from pysaic.use_cases.get_user_for_irc import get_user_for_irc
from pysaic.use_cases.local_server import (
    ask_instance_to_focus,
    game_message_processor,
    get_game_server,
    get_pysaic_localserver,
)
from pysaic.use_cases.notification_registry import (
    check_and_register_uri_protocol,
)

logger = logging.getLogger("pysaic")


def set_up_irc_client(loop, config):
    from pysaic.handlers import handle_nickname_in_use, log_all_events

    logger.debug("Setting up irc client")
    irc = PySaicIrcProtocol(
        [
            # BasicIPServer, not Server: only it accepts ssl_ctx.
            BasicIPServer(
                host=config.server.host,
                port=config.server.port,
                is_ssl=config.server.ssl,
                ssl_ctx=(
                    create_irc_ssl_context() if config.server.ssl else None
                ),
                password=config.server.password,
            )
        ],
        nick=config.nick,
        user=get_user_for_irc(),
        loop=loop,
        logger=logger.getChild("irc_protocol"),
        realname=APP_IDENTITY,
    )

    irc.register("*", log_all_events)

    irc.register(
        IrcEvents.ERROR_NICKNAME_IN_USE.value,
        partial(handle_nickname_in_use, config=config),
    )

    return irc


def bind_incoming_queue(irc, incoming_queue, config, state, outgoing_queue):
    from pysaic.handlers import (
        handle_channel_topic,
        handle_end_of_names,
        handle_error_in_nickname,
        handle_kick,
        handle_message_of_the_day,
        handle_mode,
        handle_names,
        handle_nick_change_event,
        handle_notice,
        handle_part_event,
        handle_privmsg,
        handle_simple_event,
        handle_user_banned,
        handle_welcome_message,
        not_in_a_channel,
    )

    logger.debug("Binding incoming queue")
    irc.register(
        IrcEvents.Message_of_the_Day_End.value,
        partial(
            handle_welcome_message,
            config=config,
            state=state,
            outgoing_queue=outgoing_queue,
        ),
    )
    irc.register(
        IrcEvents.MODE.value,
        partial(handle_mode, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.PRIVMSG.value,
        partial(handle_privmsg, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.PART.value,
        partial(handle_part_event, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.QUIT.value,
        partial(
            handle_simple_event, incoming_queue=incoming_queue, state=state
        ),
    )
    irc.register(
        IrcEvents.JOIN.value,
        partial(
            handle_simple_event, incoming_queue=incoming_queue, state=state
        ),
    )
    irc.register(
        IrcEvents.NICK.value,
        partial(handle_nick_change_event, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.USER.value,
        partial(handle_nick_change_event, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.NOTICE.value,
        partial(
            handle_notice,
            incoming_queue=incoming_queue,
            config=config,
            state=state,
        ),
    )
    irc.register(
        IrcEvents.END_OF_NAMES.value,
        partial(
            handle_end_of_names,
            incoming_queue=incoming_queue,
            config=config,
        ),
    )
    irc.register(
        IrcEvents.NAMES.value,
        partial(handle_names, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.CHANNEL_TOPIC.value,
        partial(handle_channel_topic, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.TOPIC.value,
        partial(handle_channel_topic, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.BANNED_FROM_CHANNEL.value,
        partial(handle_user_banned, incoming_queue=incoming_queue),
    )
    irc.register(
        IrcEvents.KICK.value,
        partial(
            handle_kick,
            config=config,
            incoming_queue=incoming_queue,
            state=state,
        ),
    )
    irc.register(
        IrcEvents.NOT_IN_THE_CHANNEL.value,
        not_in_a_channel,
    )
    irc.register(
        IrcEvents.Message_of_the_Day_Start.value,
        handle_message_of_the_day,
    )
    irc.register(
        IrcEvents.Message_of_the_Day_End.value,
        handle_message_of_the_day,
    )
    irc.register(IrcEvents.ERROR_IN_NICKNAME.value, handle_error_in_nickname)


def put_as_incoming_simple_event(content, queue, event_class):
    queue.put_nowait(
        IncomingEvent("pysaic", "pysaic", event=event_class(content))
    )


def setup_inject(
    binder,
    app,
    state,
    incoming_queue,
    outgoing_queue,
    config,
    loop,
    irc: PySaicIrcProtocol,
):
    logger.debug("Configuring inject")
    from pysaic.ui.app import App

    binder.bind_to_provider(App, lambda: app)
    binder.bind_to_provider(State, lambda: state)
    binder.bind_to_provider(IncomingQueue, lambda: incoming_queue)
    binder.bind_to_provider(OutgoingQueue, lambda: outgoing_queue)
    binder.bind_to_provider(Config, lambda: config)
    binder.bind_to_provider(asyncio.AbstractEventLoop, lambda: loop)
    binder.bind_to_provider(PySaicIrcProtocol, lambda: irc)


def initialize_logging():
    if (PROJECT_PATH / "logging_conf.json").exists():
        try:
            print("Loading logging configuration from logging_conf.json")
            with open(WORKDIR / "logging_conf.json") as file:
                data = json.load(file)
                pprint(data)
                logging.config.dictConfig(data)
        except Exception as error:
            print(
                "Failed to load logging configuration from logging_conf.json, falling back to default configuration",
                error,
            )
            print(traceback.format_exc())
        else:
            return
    logging.config.dictConfig(get_log_config())


def open_chat_history(config: Config) -> ChatHistory:
    history = ChatHistory.open(HISTORY_DB_PATH, config.server.host)
    history.prune(config.history_retention_days)
    # a session that was killed leaves its journal behind; fold it in now
    history.compact()
    return history


def ensure_themes_exist():
    if not THEMES_PATH.exists():
        THEMES_PATH.mkdir()

    default_theme_path = THEMES_PATH / "pysaic.yml"
    if not default_theme_path.exists():
        default_colors = ColorsConfig()
        with open(default_theme_path, "w") as file:
            yaml.dump(asdict(default_colors), file)


def main():
    incoming_queue = IncomingQueue()
    loop = asyncio.new_event_loop()
    try:
        pysaic_localserver = get_pysaic_localserver(loop, incoming_queue)
        game_server = get_game_server(loop)
    except OSError:
        logger.error("Another instance of PySAIC is already running. Exiting.")
        loop.run_until_complete(ask_instance_to_focus())
        sys.exit(0)
    success = check_and_register_uri_protocol()
    if not success:
        pysaic_localserver.close()
        game_server.close()
        loop.close()
        sys.exit(1)
    initialize_logging()
    logger.info("Starting %s", APP_IDENTITY)
    logger.debug("WORKDIR: %s", WORKDIR)
    logger.debug("GAMEDATA_PATH: %s", GAMEDATA_PATH)
    ensure_themes_exist()
    config = Config.load_config()
    state = State(config)
    # before anything can write messages or the chat window loads them
    state.history = open_chat_history(config)

    from pysaic.use_cases.game_sync import load_saved_messages

    load_saved_messages(state, config)

    if DEBUG:
        pysaic_irc_logger_handler = PySAICIRCLoggingHandler(incoming_queue)
        irc_protocol = logging.getLogger("pysaic.irc_protocol")
        irc_protocol.addHandler(pysaic_irc_logger_handler)
        irc_protocol.setLevel(logging.DEBUG)
        irc_protocol.info("IRC logging handler initialized")
        logging.getLogger("pysaic.handlers").addHandler(
            pysaic_irc_logger_handler
        )
    outgoing_queue = OutgoingQueue()
    irc = set_up_irc_client(loop, config)

    bind_incoming_queue(irc, incoming_queue, config, state, outgoing_queue)

    logger.debug("Creating app")
    from pysaic.ui.app import App

    app = App(state, config, incoming_queue, outgoing_queue)
    prepared_callback = partial(close_everything_callback)

    from pysaic.tasks.look_for_game import look_for_game_process

    looking_for_game_task = loop.create_task(
        look_for_game_process(incoming_queue),
        name="LookForGameTask",
    )
    looking_for_game_task.add_done_callback(prepared_callback)
    app_update_task = loop.create_task(update_app(app), name="AppUpdateTask")
    app_update_task.add_done_callback(prepared_callback)
    from pysaic.tasks.outgoing_queue import outgoing_queue_processing

    outgoing_process_task = loop.create_task(
        outgoing_queue_processing(
            irc, outgoing_queue, incoming_queue, state, loop
        ),
        name="OutgoingQueueProcessingTask",
    )

    from pysaic.tasks.incoming_queue import incoming_queue_processing

    incoming_queue_processing_task = loop.create_task(
        incoming_queue_processing(state, incoming_queue, app, config),
        name="IncomingQueueProcessingTask",
    )
    incoming_queue_processing_task.add_done_callback(prepared_callback)
    game_message_processor_task = loop.create_task(
        game_message_processor(incoming_queue),
        name="GameMessageProcessorTask",
    )
    game_message_processor_task.add_done_callback(prepared_callback)
    keep_task_reference(loop.create_task(irc.connect(), name="IRCConnectTask"))
    inject.configure(
        partial(
            setup_inject,
            app=app,
            state=state,
            incoming_queue=incoming_queue,
            outgoing_queue=outgoing_queue,
            config=config,
            loop=loop,
            irc=irc,
        ),
        once=True,
        bind_in_runtime=False,
    )
    from pysaic.tasks.update_checker import update_checker

    keep_task_reference(
        loop.create_task(
            update_checker(incoming_queue), name="UpdateCheckerTask"
        )
    )
    from pysaic.use_cases.bounty_protocol import bounty_sweep_task

    keep_task_reference(
        loop.create_task(bounty_sweep_task(), name="BountySweepTask")
    )
    incoming_queue.put_nowait(
        IncomingEvent.create_information_event(f"Starting {APP_IDENTITY}.")
    )
    if state.history.unavailable_reason:
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                "Chat history is not saved this session: "
                f"{state.history.unavailable_reason}."
            )
        )
    logger.debug("Entering start processing")
    try:
        loop.run_until_complete(outgoing_process_task)
    finally:
        try:
            pysaic_localserver.close()
            game_server.close()
            loop.run_until_complete(pysaic_localserver.wait_closed())
            loop.run_until_complete(game_server.wait_closed())
            logger.info("Stopping")

            logger.info("Cancelling tasks")
            outgoing_process_task.cancel()
            app_update_task.cancel()
            for task in asyncio.all_tasks(loop):
                task.cancel()

            logger.info("Quitting irc")
            irc._quitting = True
            if irc.connected:
                try:
                    loop.run_until_complete(
                        asyncio.wait_for(irc._send("QUIT Safe"), timeout=10)
                    )
                except Exception:
                    logger.warning(
                        "Could not send QUIT to server", exc_info=True
                    )

            loop.close()
        finally:
            # closing empties the -wal journal; it must run even if
            # something above failed
            state.history.close()

    app.quit()
    sys.exit(0)


if __name__ == "__main__":
    main()
