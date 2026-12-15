"""Shared feature gates for feedback endpoints and downstream analysis."""
from fastapi import Request

from app.core.errors import FeatureDisabled


def require_surveys(request: Request) -> None:
    if not request.app.state.settings.feature_surveys:
        raise FeatureDisabled("설문 기능이 비활성화되어 있습니다 (운영 보안 검토 후 활성화)")


def require_suggestions(request: Request) -> None:
    if not request.app.state.settings.feature_suggestions:
        raise FeatureDisabled("건의함 기능이 비활성화되어 있습니다 (운영 보안 검토 후 활성화)")
