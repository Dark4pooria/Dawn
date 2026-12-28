import tempfile
import unittest
from pathlib import Path

from engine import links
from engine.problems import Problem


class LinkTests(unittest.TestCase):
    def test_reads_every_way_people_write_a_github_link(self):
        for text in ("https://github.com/someone/kart-racer/releases/", "github.com/someone/kart-racer",
                     " https://www.github.com/someone/kart-racer.git ", "http://github.com/someone/kart-racer/releases/tag/v1?x=1#y"):
            repo = links.parse(text)
            self.assertEqual((repo.kind, repo.host, repo.path), ("github", "github.com", "someone/kart-racer"), text)
            self.assertEqual((repo.owner, repo.name, repo.page), ("someone", "kart-racer", "https://github.com/someone/kart-racer"))

    def test_gitlab_projects_can_sit_in_groups(self):
        self.assertEqual(links.parse("https://gitlab.com/group/sub/tool/-/releases").path, "group/sub/tool")
        self.assertEqual(links.parse("https://codeberg.org/someone/tool/releases").kind, "forgejo")

    def test_says_so_when_a_link_is_no_use(self):
        for text in ("", "hello", "https://example.com/a/b", "https://github.com/onlyowner", "https://github.com.evil.example/a/b",
                     "https://github.com/a/../b", "https://github.com/a/b%2f..", "file:///C:/x", "https://me@github.com:80/a/b"):
            with self.assertRaises(Problem, msg=text):
                links.parse(text)


class NameTests(unittest.TestCase):
    def test_names_come_from_the_games_folder(self):
        for folder, name in {
            r"E:\Games\Console Emulator\Robot Rescue\Recomp Build\RobotPC-Hybrid-1.0.2": "Robot Rescue",
            r"E:\Games\Console Emulator\Night Harbour\REcomp": "Night Harbour",
            r"E:\Games\Handheld 2\Banana Kingdom\Recomp\BK-Setup": "Banana Kingdom",
            r"E:\Games\Handheld 2\Lantern": "Lantern",
            r"E:\Games\Handheld 2\Kart Racer World\Recomp\krw-recomp": "Kart Racer World",
            r"E:\Games\Handheld 2\Paper Planes\Recomp\PaperWeave-v0.1.26": "Paper Planes",
            r"D:\PC Programs\Mosaic City\Mosaic City-Setup": "Mosaic City",
            r"D:\PC Programs\Dancer 2\D2recomp": "Dancer 2",
            r"D:\PC Programs\Silver": "Silver",
            r"D:\PC Programs\Breeze\Wild Wind": "Wild Wind",
            r"D:\PC Programs\FarHillPredatorRecomp": "Far Hill Predator",
            r"D:\PC Programs\Star Pilot 4 Beyond": "Star Pilot 4 Beyond",
            r"D:\PC Programs\Ninja Garden 2\NinjaGarden2": "Ninja Garden 2",
            r"D:\PC Programs\Bells of Morning\BoM-Setup-0.1.1-windows": "Bells of Morning",
            r"D:\PC Programs\The Lighthouse PC Port\V2": "The Lighthouse PC Port",
            r"D:\PC Programs\Arena League 2 The Long Conflict\al2-recomp-0.2.0": "Arena League 2 The Long Conflict",
            r"D:\PC Programs\Island Chronicles X Definitive Edition\ICX-Setup": "Island Chronicles X Definitive Edition",
            r"D:\Tools\tiny-tracker": "tiny-tracker",
        }.items():
            self.assertEqual(links.name_for(folder, "repo"), name, folder)

    def test_falls_back_to_the_projects_name(self):
        self.assertEqual(links.name_for("D:\\", "tiny-tracker"), "tiny-tracker")
        self.assertEqual(links.name_for(r"D:\Games\v2", "tiny-tracker"), "tiny-tracker")
