"""Dummy plugin: a game that runs for many turns.

    "play the guessing game"
      -> "Guessing game. Easy or hard?"
    "easy"
      -> "I am thinking of a number from one to ten. What is your guess?"
    "five"
      -> "Higher. Guess again."
    ...
      -> "Yes, it was seven. You got it in three guesses. Play again?"

It is the shape real game plugins will have: a choice, a loop of questions, a
score that is remembered, another round, and a tidy end when the user says stop.
"""

from jarvis_core.sdk import Stopped, number_words

LEVELS = {"easy": 10, "hard": 100}
MAX_GUESSES = 10


def guesses(count):
    return "one guess" if count == 1 else f"{number_words(count)} guesses"


async def play_round(jarvis, level):
    """One round. Returns how many guesses it took, or None if it was abandoned."""
    top = LEVELS[level]
    secret = jarvis.random.randint(1, top)
    question = f"I am thinking of a number from one to {number_words(top)}. What is your guess?"
    try:
        for count in range(1, MAX_GUESSES + 1):
            guess = await jarvis.ask_number(question, low=1, high=top)
            if guess is None:
                await jarvis.say(f"I could not make out a guess. The number was {number_words(secret)}.")
                return None
            if guess == secret:
                await jarvis.say(f"Yes, it was {number_words(secret)}. You got it in {guesses(count)}.")
                return count
            question = "Higher. Guess again." if guess < secret else "Lower. Guess again."
    except Stopped:
        # Tell them the answer, then let the stop carry on up to run().
        await jarvis.say(f"The number was {number_words(secret)}.")
        raise
    await jarvis.say(f"That is {guesses(MAX_GUESSES)}. The number was {number_words(secret)}.")
    return None


async def run(jarvis, request):
    rounds = 0
    try:
        level = await jarvis.ask_choice("Guessing game. Easy or hard?", list(LEVELS))
        if level is None:
            await jarvis.say("I did not catch that, so we will play another time.")
            return

        while True:
            count = await play_round(jarvis, level)
            rounds += 1
            if count is not None:
                best = jarvis.store.setdefault("best", {})
                if level not in best or count < best[level]:
                    best[level] = count
                    await jarvis.say("That is a new best.")
            jarvis.store["rounds"] = jarvis.store.get("rounds", 0) + 1

            again = await jarvis.ask_yes_no("Play again?")
            if not again:
                break
    except Stopped:
        pass

    if rounds:
        await jarvis.say("Thanks for playing.")
    else:
        await jarvis.say("Okay, maybe later.")
