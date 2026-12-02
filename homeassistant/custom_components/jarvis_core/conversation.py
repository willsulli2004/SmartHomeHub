"""The Jarvis Core conversation agent.

For each request, in order:

    1. Ask Jarvis Core (its handlers: a waiting conversation, then triggers).
    2. If it passes, run Home Assistant's own agent: lights, timers, alarms and
       the custom sentences. This happens here, inside Home Assistant, so a
       timer still belongs to the satellite that asked for it.
    3. If Home Assistant does not recognise the request, ask Jarvis Core again,
       this time for its agent's answer (Claude).

If Jarvis Core cannot be reached at step 1, step 2 runs anyway, so device
commands, timers and alarms keep working. If it cannot be reached at step 3,
Home Assistant's own "I couldn't understand that" is spoken.
"""

from __future__ import annotations

import logging
from typing import Literal

from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import JarvisCoreConfigEntry
from .client import CoreReply, JarvisCoreError
from .const import DOMAIN, FALLBACK_TIMEOUT_SECONDS, FIRST_TIMEOUT_SECONDS

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JarvisCoreConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([JarvisCoreConversationEntity(entry)])


class JarvisCoreConversationEntity(conversation.ConversationEntity, conversation.AbstractConversationAgent):
    _attr_has_entity_name = True
    _attr_name = None
    # It can control the home, because it hands commands to Home Assistant's own agent.
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry: JarvisCoreConfigEntry) -> None:
        self._entry = entry
        self._client = entry.runtime_data
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Smart Home Hub",
            model="Jarvis Core",
            entry_type=dr.DeviceEntryType.SERVICE,
        )

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self._entry, self)

    async def async_will_remove_from_hass(self) -> None:
        conversation.async_unset_agent(self.hass, self._entry)
        await super().async_will_remove_from_hass()

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        # 1. Jarvis Core's own handlers.
        try:
            reply = await self._ask_core(user_input, chat_log, "first", FIRST_TIMEOUT_SECONDS)
        except JarvisCoreError as error:
            _LOGGER.warning("Jarvis Core is not answering (%s); using Home Assistant alone", error)
            return await self._home_assistant(user_input, chat_log)
        if reply is not None:
            return self._result(user_input, chat_log, reply)

        # 2. Home Assistant's own commands.
        result = await self._home_assistant(user_input, chat_log)
        response = result.response
        not_recognised = (
            response.response_type is intent.IntentResponseType.ERROR
            and response.error_code is intent.IntentResponseErrorCode.NO_INTENT_MATCH
        )
        if not not_recognised:
            return result

        # 3. Jarvis Core's agent.
        try:
            reply = await self._ask_core(user_input, chat_log, "fallback", FALLBACK_TIMEOUT_SECONDS)
        except JarvisCoreError as error:
            _LOGGER.warning("Jarvis Core did not answer the question (%s)", error)
            return result
        if reply is None:
            return result
        return self._result(user_input, chat_log, reply)

    async def _ask_core(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
        stage: str,
        timeout: float,
    ) -> CoreReply | None:
        return await self._client.converse(
            text=user_input.text,
            conversation_id=chat_log.conversation_id,
            language=user_input.language,
            device_id=user_input.device_id,
            # Which hub this came from, so a plugin can speak through it later; and
            # the note Home Assistant passes along when the hub started the
            # conversation itself, which tells Jarvis Core which plugin asked.
            satellite_id=user_input.satellite_id,
            extra_system_prompt=user_input.extra_system_prompt,
            stage=stage,
            timeout=timeout,
        )

    async def _home_assistant(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Run Home Assistant's built-in agent on the same request and conversation."""
        return await conversation.async_converse(
            self.hass,
            text=user_input.text,
            conversation_id=chat_log.conversation_id,
            context=user_input.context,
            language=user_input.language,
            agent_id=conversation.HOME_ASSISTANT_AGENT,
            device_id=user_input.device_id,
            satellite_id=user_input.satellite_id,
            extra_system_prompt=user_input.extra_system_prompt,
        )

    def _result(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
        reply: CoreReply,
    ) -> conversation.ConversationResult:
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=reply.speech)
        )
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(reply.speech)
        return conversation.ConversationResult(
            response=response,
            conversation_id=chat_log.conversation_id,
            continue_conversation=reply.continue_conversation,
        )
