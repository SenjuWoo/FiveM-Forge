"""plan: what people type when a script is broken, slow or not trusted, in three languages and with mistakes."""
import unittest

from support import run

from fivemforge import planning

WANTED = {
    "repair-findings": ["please find the bugs in my resource and repair them", "get the errors out of my script", "finde und repariere fehler im script",
                        "hay errores en mi recurso, corrigelos", "fix my scripts errors automaticaly"],
    "undo-repair": ["the fix made it worse, go back", "undo the repair", "reparatur rückgängig machen", "deshacer la reparación"],
    "try-everything": ["try whether my resource works, without the game", "test all events and commands of my resource", "funktioniert mein script überhaupt",
                       "probar mi script sin el juego"],
    "what-costs": ["my script needs too much ms in resmon", "mein script ruckelt", "mi recurso va muy lento"],
    # what must not come here
    "review-script": ["review my script"], "secure-script": ["is my script safe"], "audit-download": ["is there a virus in this leaked script"],
    "will-not-start": ["my resource does not start"], "vehicle-fix": ["my addon car is broken"], "server-backup": ["make a backup of my server"],
    "write-tests": ["write tests for my script"], "read-findings": ["check reports a false alarm"], "server-performance": ["my server lags"],
}


class Routes(unittest.TestCase):
    def test_requests_reach_their_route(self):
        for route, requests in WANTED.items():
            for text in requests:
                with self.subTest(text):
                    rows = planning.rank(text)[0]
                    self.assertEqual(route, rows[0][1]["id"] if rows else None)

    def test_messages_that_name_no_place_to_look(self):
        for text, wanted in (("Execution of native 00000000fa29d35d in script host failed.", "DoesEntityExist"),
                             ("Uncaught TypeError: Cannot read properties of undefined (reading 'price')", "SendNUIMessage"),
                             ("TypeError: Cannot set property 'innerText' of null", "id")):
            with self.subTest(text):
                self.assertIn(wanted, run("explain", text, code=0)["items"][0]["fix"])


if __name__ == "__main__":
    unittest.main()
