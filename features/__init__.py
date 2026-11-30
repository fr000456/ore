"""Feature modules for horse race prediction.

Each module adds a category of features into a shared dict. The orchestrator
(feature_engineering.calculate_horse_features) calls them in a fixed order.
Add new features by creating/extending a module — no changes needed elsewhere.
"""
