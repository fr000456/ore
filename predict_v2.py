"""v2 model loading and inference for the 4-division x 2-target setup."""

import os
import pickle

import numpy as np

from feature_engineering import NULL_AS_NAN_FEATURES

MODEL_FILES = {
    'maiden': {
        'top3': 'model_v2_maiden_top3.pkl',
        'win': 'model_v2_maiden_win.pkl',
    },
    'condition': {
        'top3': 'model_v2_condition_top3.pkl',
        'win': 'model_v2_condition_win.pkl',
    },
    'open': {
        'top3': 'model_v2_open_top3.pkl',
        'win': 'model_v2_open_win.pkl',
    },
    'gi': {
        'top3': 'model_v2_gi_top3.pkl',
        'win': 'model_v2_gi_win.pkl',
    },
}

DIVISION_RANGES = {
    'maiden': (0, 1),
    'condition': (2, 4),
    'open': (5, 8),
    'gi': (9, 9),
}

_models_cache = {}


def division_of(race_class):
    try:
        value = int(race_class)
    except (TypeError, ValueError):
        return None
    for name, (lo, hi) in DIVISION_RANGES.items():
        if lo <= value <= hi:
            return name
    return None


def _load_model(division, target):
    key = (division, target)
    if key in _models_cache:
        return _models_cache[key]
    filename = MODEL_FILES[division][target]
    if not os.path.isfile(filename):
        _models_cache[key] = None
        return None
    with open(filename, 'rb') as f:
        data = pickle.load(f)
    _models_cache[key] = data
    return data


def load_division_models(division):
    """Return {'top3': artifact|None, 'win': artifact|None} for a division."""
    return {
        'top3': _load_model(division, 'top3'),
        'win': _load_model(division, 'win'),
    }


def predict_probability(model_data, features_dict):
    """Predict a single probability for one horse's feature dict."""
    model = model_data['model']
    feature_columns = model_data['feature_columns']
    row = []
    for col in feature_columns:
        value = features_dict.get(col)
        if value is None:
            row.append(np.nan if col in NULL_AS_NAN_FEATURES else 0.0)
        else:
            row.append(float(value))
    X = np.array([row])
    return float(model.predict(X, num_iteration=model.best_iteration)[0])
