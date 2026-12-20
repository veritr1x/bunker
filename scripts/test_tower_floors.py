#!/usr/bin/env python3
"""Which master tower_floors.py reads a run's floors from."""

import tower_floors as tf


class TestPick:
    def test_the_newest_master_before_the_run(self):
        assert tf.pick([10, 20, 30], 25) == 20

    def test_a_run_before_every_master_takes_the_oldest(self):
        assert tf.pick([10, 20, 30], 5) == 10
