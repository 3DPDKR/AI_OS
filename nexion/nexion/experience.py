"""Offline contextual reward learner; proposes only, never actuates."""
from math import isfinite

class ExperiencePolicy:
    def __init__(self, alpha=0.2, max_contexts=128):
        if not isfinite(alpha) or not 0 < alpha <= 1:
            raise ValueError('invalid alpha')
        if type(max_contexts) is not int or not 1 <= max_contexts <= 4096:
            raise ValueError('invalid capacity')
        self.alpha = alpha
        self.max_contexts = max_contexts
        self._scores = {}

    @staticmethod
    def _label(value):
        if not isinstance(value, str) or not 1 <= len(value) <= 64:
            raise ValueError('invalid label')
        return value

    def learn(self, context, action, reward):
        context, action = self._label(context), self._label(action)
        if isinstance(reward, bool) or not isfinite(reward) or not 0 <= reward <= 1:
            raise ValueError('invalid reward')
        if context not in self._scores:
            if len(self._scores) >= self.max_contexts:
                raise ValueError('context capacity exhausted')
            self._scores[context] = {}
        scores = self._scores[context]
        if action not in scores and len(scores) >= 32:
            raise ValueError('action capacity exhausted')
        old = scores.get(action, 0.5)
        scores[action] = old + self.alpha * (float(reward) - old)

    def propose(self, context, allowed_actions):
        context = self._label(context)
        actions = sorted(set(self._label(a) for a in allowed_actions))
        if not actions:
            return None
        scores = self._scores.get(context, {})
        return max(actions, key=lambda a: scores.get(a, 0.5))
