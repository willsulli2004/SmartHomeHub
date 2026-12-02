import random

from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("demo_guessing_game")
SEED = 3
# What the game will pick with this seed, worked out the same way it does.
EASY_SECRET = random.Random(SEED).randint(1, 10)
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def start(level="easy", **kwargs):
    talk = PLUGIN.conversation(seed=SEED, **kwargs)
    assert talk.say("Play the guessing game.") == "Guessing game. Easy or hard?"
    assert talk.say(level).startswith("I am thinking of a number from one to")
    return talk


def test_a_full_round_with_higher_and_lower():
    talk = start()
    low, high = EASY_SECRET - 1, EASY_SECRET + 1
    guesses = 1
    if low >= 1:
        assert talk.say(str(low)) == "Higher. Guess again."
        guesses += 1
    if high <= 10:
        assert talk.say(WORDS[high]) == "Lower. Guess again."
        guesses += 1
    said = talk.say(str(EASY_SECRET))
    assert said.startswith(f"Yes, it was {WORDS[EASY_SECRET]}. You got it in {WORDS[guesses]} guesses.")
    assert said.endswith("That is a new best. Play again?")
    assert talk.listening
    assert talk.say("no thanks") == "Thanks for playing."
    assert talk.finished
    assert talk.store == {"best": {"easy": guesses}, "rounds": 1}


def test_a_second_round_and_the_best_score_is_kept():
    talk = start(store={"best": {"easy": 1}, "rounds": 5})
    assert "Play again?" in talk.say(str(EASY_SECRET))
    assert "new best" not in talk.transcript[-1][1]  # one guess only equals the best
    assert talk.say("yes").startswith("I am thinking of a number")
    assert talk.listening
    talk.say("stop")
    assert talk.finished
    assert talk.store["best"] == {"easy": 1} and talk.store["rounds"] == 6


def test_stop_mid_round_reveals_the_number_and_says_goodbye():
    talk = start()
    wrong = 1 if EASY_SECRET != 1 else 2
    talk.say(str(wrong))
    assert talk.say("Stop.") == f"The number was {WORDS[EASY_SECRET]}. Okay, maybe later."
    assert talk.finished and not talk.failed


def test_stop_at_the_first_question():
    talk = PLUGIN.conversation()
    talk.say("start a guessing game")
    assert talk.say("never mind") == "Okay, maybe later."


def test_hard_uses_one_to_one_hundred():
    talk = PLUGIN.conversation(seed=SEED)
    talk.say("test guessing game")
    assert talk.say("hard") == "I am thinking of a number from one to one hundred. What is your guess?"


def test_an_unclear_level_is_asked_again_then_dropped():
    talk = PLUGIN.conversation()
    talk.say("play guessing game")
    assert talk.say("purple") == "Please say easy or hard."
    assert talk.say("purple") == "I did not catch that, so we will play another time."
    assert talk.finished


def test_a_guess_out_of_range_is_asked_again():
    talk = start()
    assert talk.say("fifty") == "I need a number from one to ten."
    assert talk.listening


def test_ten_wrong_guesses_ends_the_round():
    talk = start()
    wrong = "1" if EASY_SECRET != 1 else "2"
    for _ in range(9):
        assert talk.say(wrong) in ("Higher. Guess again.", "Lower. Guess again.")
    assert talk.say(wrong) == f"That is ten guesses. The number was {WORDS[EASY_SECRET]}. Play again?"
