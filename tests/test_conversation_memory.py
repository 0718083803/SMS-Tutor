import unittest
from unittest.mock import patch

from app import engine
from app.session import Problem, Session, SessionStore


QUESTION = "Explain why plants need nitrogen to grow."


class ConversationMemoryTests(unittest.TestCase):
    def test_six_turn_nitrogen_followup_sequence(self):
        expected = [
            "Nitrogen helps plants make proteins and chlorophyll.",
            "Plants need nitrogen to build proteins for growth.",
            "Legumes add nitrogen to soil, helping crops grow.",
            "Without nitrogen, plants grow slowly and leaves turn yellow.",
            "Two effects are slow growth and yellow leaves.",
            "Slow growth means the plant makes fewer cells and stays small.",
        ]
        followups = [
            QUESTION,
            "Explain again.",
            "Give me an example.",
            "What happens if the plant lacks it?",
            "Give me two effects.",
            "Explain the first effect again.",
        ]
        session = Session(id="nitrogen-test")
        generated_contexts = []

        def fake_generate(lang, question, answer, builder=None, builder_arg=None,
                          preferred_model=None):
            messages = builder(lang, question, answer, builder_arg)
            prompt = "\n".join(message["content"] for message in messages)
            if question != QUESTION:
                self.assertIn(f"Original question: {QUESTION}", prompt)
                self.assertIn(f"New learner follow-up: {question}", prompt)
                generated_contexts.append(prompt)
            return expected[len(session.turns) // 2], "mock-caimex"

        def classify_only_before_context(text):
            self.assertIsNone(session.problem, "follow-up reached syllabus classification")
            return False

        with patch.object(engine, "_generate", side_effect=fake_generate), \
             patch.object(engine, "_classify_off_syllabus",
                          side_effect=classify_only_before_context):
            replies = [engine.respond(session, text) for text in followups]

        self.assertEqual([reply.text for reply in replies], expected)
        self.assertTrue(all(len(reply.text) <= 160 for reply in replies))
        self.assertEqual(len(session.turns), 12)
        self.assertEqual(len(generated_contexts), 5)
        self.assertTrue(all(QUESTION in prompt for prompt in generated_contexts))
        self.assertEqual(
            [turn.text for turn in session.turns if turn.role == "user"],
            followups,
        )

    def test_local_language_survives_english_followup_commands(self):
        cases = [
            ("sn", "Chii chinonzi oxygen debt?", "Explain again."),
            ("nd", "Kuyini i-oxygen debt?", "Give me an example."),
        ]
        for language, question, followup in cases:
            with self.subTest(language=language):
                session = Session(
                    id=f"{language}-test",
                    lang=language,
                    problem=Problem("concept", question, "A stored explanation.", []),
                )
                session.turns.extend([
                    engine.Turn("user", question, lang=language),
                    engine.Turn("tutor", "Stored explanation.", lang=language),
                ])
                with patch.object(
                    engine, "_generate",
                    return_value=("Mhinduro iri mumutauro wakasarudzwa.", "mock-caimex"),
                ):
                    reply = engine.respond(session, followup)
                self.assertEqual(reply.lang, language)
                self.assertEqual(session.turns[-2].lang, language)

    def test_sessions_are_isolated_and_reset_clears_memory(self):
        store = SessionStore()
        first = store.create()
        second = store.create()
        first.problem = Problem("concept", QUESTION, "Nitrogen builds proteins.", [])
        first.turns.append(engine.Turn("user", QUESTION, lang="en"))

        self.assertNotEqual(first.id, second.id)
        self.assertIsNone(second.problem)
        self.assertEqual(second.turns, [])

        reset = store.reset(first.id)
        self.assertEqual(reset.id, first.id)
        self.assertIsNone(reset.problem)
        self.assertEqual(reset.turns, [])


if __name__ == "__main__":
    unittest.main()
