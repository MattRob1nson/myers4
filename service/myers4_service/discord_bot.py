"""Discord front end. The only module that imports discord.py.

The rules live in core.py; this file only maps Discord events to it and publishes messages.
It has not been run against Discord by the test suite.
"""

import asyncio
import logging
import re
import time
from typing import Any

import discord
from discord import app_commands

from . import views
from .config import Config
from .core import Core, PollView

log = logging.getLogger(__name__)

EDIT_INTERVAL = 5.0
ALERT_INTERVAL = 60.0


def _role_ids(user: discord.abc.User) -> set[int]:
    return {role.id for role in user.roles} if isinstance(user, discord.Member) else set()


def _in_scope(config: Config, interaction: discord.Interaction[Any]) -> bool:
    return interaction.guild_id == config.guild_id and interaction.channel_id == config.channel_id


async def _reply(interaction: discord.Interaction[Any], text: str) -> None:
    await interaction.response.send_message(
        text, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
    )


async def _guard(interaction: discord.Interaction[Any]) -> "Bot | None":
    bot = interaction.client
    assert isinstance(bot, Bot)
    if _in_scope(bot.config, interaction):
        return bot
    await _reply(interaction, "Use the Myers4 channel.")
    return None


async def _vote(interaction: discord.Interaction[Any], match_id: str, map_id: str) -> None:
    bot = await _guard(interaction)
    if bot is None:
        return
    if not views.may_vote(_role_ids(interaction.user), bot.config.voter_role_id):
        await _reply(interaction, "You do not have the voter role.")
        return
    result = bot.core.cast_vote(interaction.user.id, match_id, map_id)
    await _reply(interaction, views.VOTE_REPLIES[result])


class VoteButton(
    discord.ui.DynamicItem[discord.ui.Button[discord.ui.View]],
    template=r"m4v:(?P<match>b[0-9]{1,9}-[0-9]{1,9}):(?P<map>mp_[a-z_]{1,32})",
):
    """Persistent: the custom_id carries everything, so it works after a restart."""

    def __init__(self, match_id: str, map_id: str, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.primary,
                custom_id=views.custom_id(match_id, map_id),
            )
        )
        self.match_id = match_id
        self.map_id = map_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction[Any],
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> "VoteButton":
        return cls(match["match"], match["map"], match["map"])

    async def callback(self, interaction: discord.Interaction[Any]) -> None:
        await _vote(interaction, self.match_id, self.map_id)


class ConfirmRestart(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=30)

    @discord.ui.button(label="Restart the round", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction[Any], button: discord.ui.Button["ConfirmRestart"]
    ) -> None:
        bot = await _guard(interaction)
        if bot is None:
            return
        actor = f"discord:{interaction.user.id}"
        # Checked again here: rights may have changed since the command was used.
        if not bot.is_admin(interaction.user):
            bot.core.audit(actor, "restart_round", "denied")
            await _reply(interaction, "Admins only.")
            return
        self.stop()
        result = bot.core.request_restart(actor)
        await interaction.response.edit_message(content=views.RESTART_REPLIES[result], view=None)


class Bot(discord.Client):
    def __init__(self, config: Config, core: Core) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True  # not privileged; needed to notice a deleted poll message
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.config = config
        self.core = core
        self.tree = app_commands.CommandTree(self)
        self._sent: dict[str, tuple[int, str, bool]] = {}  # match -> message, text, open
        self._edited: dict[str, float] = {}
        self._alerts: dict[str, str] = {}
        self._last_alert = 0.0
        self._publisher: asyncio.Task[None] | None = None
        self._register()

    def is_admin(self, user: discord.abc.User) -> bool:
        return views.is_admin(
            user.id, _role_ids(user), self.config.admin_user_ids, self.config.admin_role_ids
        )

    def _register(self) -> None:
        guild = discord.Object(id=self.config.guild_id)

        @self.tree.command(name="status", description="Current round", guild=guild)
        async def status(interaction: discord.Interaction[Any]) -> None:
            if await _guard(interaction):
                await _reply(
                    interaction, views.status_text(self.core.status_view(), self.core.pool)
                )

        @self.tree.command(name="players", description="Who is playing", guild=guild)
        async def players(interaction: discord.Interaction[Any]) -> None:
            if await _guard(interaction):
                await _reply(interaction, views.players_text(self.core.players_view()))

        @self.tree.command(name="rotation", description="Map rotation", guild=guild)
        async def rotation(interaction: discord.Interaction[Any]) -> None:
            if await _guard(interaction):
                text = views.rotation_text(self.core.rotation_view(), self.core.pool)
                await _reply(interaction, text)

        @self.tree.command(name="vote", description="Vote for the next map", guild=guild)
        async def vote(interaction: discord.Interaction[Any]) -> None:
            if not await _guard(interaction):
                return
            current = self.core.status_view()
            poll = current.poll
            if poll is None or poll.state != "open":
                await _reply(interaction, "No vote is open.")
                return
            await interaction.response.send_message(
                views.poll_text(poll, current, self.core.pool),
                view=self._buttons(poll),
                ephemeral=True,
            )

        @self.tree.command(name="restart", description="Restart the round (admin)", guild=guild)
        async def restart(interaction: discord.Interaction[Any]) -> None:
            if not await _guard(interaction):
                return
            if not self.is_admin(interaction.user):
                self.core.audit(f"discord:{interaction.user.id}", "restart_round", "denied")
                await _reply(interaction, "Admins only.")
                return
            await interaction.response.send_message(
                "Restart the current round?", view=ConfirmRestart(), ephemeral=True
            )

        @self.tree.command(name="help", description="How Myers4 works", guild=guild)
        async def help_command(interaction: discord.Interaction[Any]) -> None:
            if await _guard(interaction):
                await _reply(interaction, views.HELP_TEXT)

    def _buttons(self, poll: PollView) -> discord.ui.View:
        view = discord.ui.View(timeout=None)
        for map_id in poll.candidates:
            view.add_item(VoteButton(poll.match_id, map_id, self.core.pool.name(map_id)))
        return view

    async def setup_hook(self) -> None:
        self.add_dynamic_items(VoteButton)
        await self.tree.sync(guild=discord.Object(id=self.config.guild_id))
        self._publisher = asyncio.create_task(self._publish_loop())

    async def close(self) -> None:
        if self._publisher is not None:
            self._publisher.cancel()
        await super().close()

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        for match_id, (message_id, _, _) in list(self._sent.items()):
            if message_id == payload.message_id:
                del self._sent[match_id]
                self.core.set_message_id(match_id, None)

    async def _publish_loop(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                await self._publish()
            except Exception as exc:  # a Discord outage must never end the loop
                log.warning("discord publish failed: %s", type(exc).__name__)
            await asyncio.sleep(1)

    async def _publish(self) -> None:
        channel = self.get_partial_messageable(self.config.channel_id)
        for note in self.core.drain_notifications():
            if note.kind == "alert":
                self._alerts[note.key] = note.detail
        now = time.monotonic()
        if self._alerts and now - self._last_alert >= ALERT_INTERVAL:
            self._last_alert = now
            text = "\n".join(views.alert_text(d) for d in self._alerts.values())
            self._alerts.clear()
            await channel.send(text)

        status = self.core.status_view()
        for poll in self.core.polls_to_publish():
            key = poll.match_id
            if time.monotonic() - self._edited.get(key, 0.0) < EDIT_INTERVAL:
                continue
            is_open = poll.state == "open"
            text = views.poll_text(poll, status, self.core.pool)
            if poll.message_id is not None:
                if self._sent.get(key) == (poll.message_id, text, is_open):
                    continue
                self._edited[key] = time.monotonic()
                try:
                    message = channel.get_partial_message(poll.message_id)
                    await message.edit(content=text, view=self._buttons(poll) if is_open else None)
                    self._sent[key] = (poll.message_id, text, is_open)
                    continue
                except discord.NotFound:
                    self.core.set_message_id(key, None)
            if is_open:
                self._edited[key] = time.monotonic()
                # Also reached after a deletion: a new message for the same poll.
                sent = await channel.send(text, view=self._buttons(poll))
                self.core.set_message_id(key, sent.id)
                self._sent[key] = (sent.id, text, True)


async def run_bot(config: Config, core: Core) -> None:
    """Keep the bot running; failures back off and never reach the HTTP side."""
    delay = 5.0
    while True:
        bot = Bot(config, core)
        started = time.monotonic()
        try:
            await bot.start(config.discord_token)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # type only: messages could carry request details
            log.error("discord bot stopped: %s", type(exc).__name__)
        finally:
            await bot.close()
        if time.monotonic() - started > 600:
            delay = 5.0
        await asyncio.sleep(delay)
        delay = min(delay * 2, 300.0)
