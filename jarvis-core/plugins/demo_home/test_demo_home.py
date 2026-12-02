from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("demo_home")
SWITCH = "input_boolean.jarvis_test_switch"


def test_reads_flips_and_reads_again():
    talk = PLUGIN.conversation(home={SWITCH: "off"})
    assert talk.say("Test the switch.") == "The test switch was off. I turned it on."
    assert talk.finished
    assert talk.state(SWITCH) == "on"
    assert talk.calls == [("input_boolean.toggle", {"entity_id": SWITCH})]


def test_flips_the_other_way():
    talk = PLUGIN.conversation(home={SWITCH: "on"})
    assert talk.say("test switch") == "The test switch was on. I turned it off."
    assert talk.state(SWITCH) == "off"


def test_a_missing_switch_is_said_not_crashed():
    talk = PLUGIN.conversation()
    assert talk.say("test the switch") == "I cannot find the Jarvis test switch."
    assert talk.calls == [] and not talk.failed


def test_something_not_in_the_manifest_is_refused():
    talk = PLUGIN.conversation(home={"light.any_light": "off"})
    assert talk.say("test a forbidden call") == "That was refused, as it should be."
    assert talk.calls == [] and talk.state("light.any_light") == "off"


def test_an_unreachable_home_is_said_not_crashed():
    talk = PLUGIN.conversation(home={SWITCH: "off"})
    talk.home.unreachable = True
    assert talk.say("test the switch") == "I could not reach the home just now."
    assert not talk.failed
