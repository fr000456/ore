import unittest

from feature_engineering import calculate_horse_features, parse_date


class DirtSecondStartPatternTests(unittest.TestCase):
    def calculate_features(self, history, target_date):
        return calculate_horse_features(
            'horse-1',
            history,
            parse_date(target_date),
            1200,
            'ダート',
            '中山',
            1,
        )

    def test_pattern_applies_to_literal_second_dirt_start(self):
        history = [{
            'race_date': '2026/10/18',
            'surface': 'ダート',
            'distance': 1200,
            'finish_position': 6,
            'last_3f_rank': 1,
            'bikou': '出遅れ',
        }]

        features = self.calculate_features(history, '2026/11/01')

        self.assertEqual(features['total_races'], 1)
        self.assertEqual(features['is_dirt_2nd'], 1)
        self.assertEqual(features['prev_delay_best_l3f'], 1)
        self.assertEqual(features['dirt_2nd_prev_delay_best_l3f'], 1)

    def test_pattern_applies_after_layoff_reset_on_third_career_start(self):
        history = [
            {
                'race_date': '2026/10/18',
                'surface': 'ダート',
                'distance': 1200,
                'finish_position': 6,
                'last_3f_rank': 1,
                'bikou': '出遅れ',
            },
            {
                'race_date': '2026/08/08',
                'surface': 'ダート',
                'distance': 1200,
                'finish_position': 7,
            },
        ]

        features = self.calculate_features(history, '2026/12/06')

        self.assertEqual(features['total_races'], 2)
        self.assertEqual(features['is_dirt_2nd'], 1)
        self.assertEqual(features['dirt_2nd_prev_delay_best_l3f'], 1)

    def test_pattern_is_zero_when_current_race_is_not_dirt_second_start(self):
        history = [{
            'race_date': '2026/10/18',
            'surface': '芝',
            'distance': 1200,
            'finish_position': 6,
            'last_3f_rank': 1,
            'bikou': '出遅れ',
        }]

        features = self.calculate_features(history, '2026/11/01')

        self.assertEqual(features['prev_delay_best_l3f'], 1)
        self.assertEqual(features['is_dirt_2nd'], 0)
        self.assertEqual(features['dirt_2nd_prev_delay_best_l3f'], 0)


if __name__ == '__main__':
    unittest.main()
