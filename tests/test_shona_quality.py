import unittest
from unittest.mock import patch

from app import engine, language, solver, terminology, validator
from app.session import Problem, Session, Turn


QUALITY_QUESTIONS = [
    ("Chii chinonzi photosynthesis?", "photosynthesis"),
    ("Sei zvirimwa zvichida nitrogen?", "nitrogen"),
    ("Chii chinoitika kana mvura ikapisa yoshanduka kuita mhute?", "evaporation"),
    ("Sei Mwedzi uchiratidzika kuchinja chimiro?", "Moon phases"),
    ("Kana mota yafamba makiromita 120 mumaawa maviri, speed yayo ndeipi?", "speed"),
    ("Tsanangura kuti percentage inorevei.", "percentage"),
    ("Ndeupi musiyano uripo pakati pearea neperimeter?", "area"),
    ("Chii chinokonzera kunaya kwemvura?", "rainfall"),
    ("Kutemwa kwemiti kunokanganisa sei nharaunda?", "deforestation"),
    ("Chii chinonzi erosion?", "erosion"),
]


class ShonaQualityPromptTests(unittest.TestCase):
    def test_quality_questions_have_relevant_glossary_entries(self):
        for question, expected_term in QUALITY_QUESTIONS:
            with self.subTest(question=question):
                glossary = terminology.format_shona_glossary(question)
                self.assertIn(expected_term, glossary)
                system = engine._open_builder("sn", question, "", "")[0]["content"]
                self.assertIn("natural, standard Zimbabwean Shona", system)
                self.assertIn(expected_term, system)

    def test_translation_prompt_is_adaptive_and_uses_system_role(self):
        builder = engine._translate_builder(
            "The seasons change because Earth's axis is tilted as it orbits the Sun.",
            "sn",
        )
        messages = builder("sn", "", "", None)
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("do not translate word-for-word", messages[0]["content"])
        self.assertIn("Mwaka unoshanduka", messages[0]["content"])
        self.assertIn("Kusungirira kwaEarth paaxis yayo", messages[0]["content"])

    def test_direct_shona_generation_is_primary_when_valid(self):
        question = "Sei Mwedzi uchiratidzika kuchinja chimiro?"
        direct_answer = "Mwedzi unoratidzika wakasiyana nokuti Zuva rinovhenekera zvikamu zvawo."
        with patch.object(engine, "_translate_to_english", return_value="Why does the Moon have phases?"), \
             patch.object(engine, "_generate", return_value=(direct_answer, "mock-caimex")), \
             patch.object(engine, "_translate_builder",
                          side_effect=AssertionError("valid direct Shona was translated")):
            reply = engine._handle_open(Session(id="direct-shona"), question, "sn")
        self.assertEqual(reply.text, direct_answer)
        self.assertEqual(reply.subject, "science")
        self.assertLessEqual(len(reply.text), 160)

    def test_mixed_language_topic_classification_and_speed_solver(self):
        self.assertEqual(
            engine._guess_subject("Chii chinoitika kana mvura ikapisa yoshanduka kuita mhute?"),
            "science",
        )
        self.assertEqual(
            engine._guess_subject("Sei Mwedzi uchiratidzika kuchinja chimiro?"),
            "science",
        )
        solved = solver.try_solve(
            "Kana mota yafamba makiromita 120 mumaawa maviri, speed yayo ndeipi?"
        )
        self.assertIsNotNone(solved)
        self.assertEqual(solved.answer, "60 km/h")

    def test_glossary_answers_are_grounded_for_known_shona_concepts(self):
        cases = [
            ("Sei zvirimwa zvichida nitrogen?", "nitrogen", "science"),
            ("Chii chinoitika kana mvura ikapisa yoshanduka kuita mhute?", "mhute", "science"),
            ("Sei Mwedzi uchiratidzika kuchinja chimiro?", "Zuva", "science"),
            ("Ndeupi musiyano uripo pakati pearea neperimeter?", "perimeter", "maths"),
            ("Kutemwa kwemiti kunokanganisa sei nharaunda?", "kukukura ivhu", "geography"),
        ]
        for question, expected, subject in cases:
            with self.subTest(question=question):
                result = terminology.answer_shona_question(question)
                self.assertIsNotNone(result)
                answer, actual_subject = result
                self.assertIn(expected, answer)
                self.assertEqual(actual_subject, subject)
                self.assertLessEqual(len(answer), 160)

    def test_shona_followup_variants_use_context_commands(self):
        self.assertEqual(language.detect_command("Ndipe muenzaniso."), "example")
        self.assertEqual(language.detect_command("Ramba mberi."), "next")
        session = Session(
            id="shona-followups",
            lang="sn",
            problem=Problem("concept", "Sei zvirimwa zvichida nitrogen?", "Miti inoda nitrogen.", []),
        )
        checks = [
            ("Tsanangura zvakare.", "again"),
            ("Ndipe muenzaniso.", "example"),
            ("Sei izvozvo zvichiitika?", "why"),
            ("Ramba mberi.", "next"),
            ("Izvozvo zvinorevei?", "answer"),
        ]
        with patch.object(engine, "_handle_contextual_followup", return_value=Turn("tutor", "test")) as follow:
            for prompt, expected_mode in checks:
                with self.subTest(prompt=prompt):
                    engine._route(session, prompt, "sn")
                    self.assertEqual(follow.call_args.args[-1], expected_mode)

    def test_shona_glossary_and_style_do_not_leak_into_other_languages(self):
        for lang in ("en", "nd"):
            system = engine._open_builder(lang, "What causes seasons?", "", "")[0]["content"]
            self.assertNotIn("SHONA STYLE", system)
            self.assertNotIn("Preferred Shona terminology", system)

    def test_glossary_entries_are_expandable_and_include_usage(self):
        required = {"english", "shona", "subject", "example", "aliases"}
        self.assertTrue(terminology.SHONA_GLOSSARY)
        for entry in terminology.SHONA_GLOSSARY:
            self.assertTrue(required.issubset(entry))
            self.assertTrue(entry["english"])
            self.assertTrue(entry["shona"])
            self.assertTrue(entry["subject"])
            self.assertTrue(entry["example"])
            self.assertTrue(entry["aliases"])

    def test_quality_validator_rejects_repeated_or_corrupted_text(self):
        self.assertFalse(validator.validate("Mvura yomvura yomvura inokwira.", "sn")["quality_ok"])
        self.assertFalse(validator.validate("Mhinduro: mhute�.", "sn")["quality_ok"])
        self.assertTrue(validator.validate("Mvura painopisa, inoshanduka kuita mhute.", "sn")["quality_ok"])


if __name__ == "__main__":
    unittest.main()
