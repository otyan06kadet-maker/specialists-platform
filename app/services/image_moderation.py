"""
Проверка фото на 18+/неприемлемый контент (раздел 5, 9 ТЗ).

Абстракция аналогична платёжным провайдерам: конкретная реализация
подключается через ImageModerationProvider, остальной код от неё не зависит.
Готовых бесплатных вариантов несколько — например, AWS Rekognition
(DetectModerationLabels), Google Cloud Vision (SafeSearch), Sightengine,
или self-hosted NSFW-классификатор. Ниже — интерфейс + заглушка для
разработки без реального провайдера.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ImageModerationResult:
    is_flagged: bool          # True — вероятно неприемлемый контент
    confidence: float         # 0..1
    categories: list[str]     # напр. ["explicit_nudity"]


class ImageModerationProvider(ABC):
    @abstractmethod
    async def check_image(self, file_bytes: bytes) -> ImageModerationResult:
        ...


class StubImageModerationProvider(ImageModerationProvider):
    """
    Заглушка для разработки/тестов: ничего не блокирует автоматически,
    всё уходит на ручную проверку админом (безопасное поведение по умолчанию).
    Замените на реальный провайдер перед продакшеном.
    """

    async def check_image(self, file_bytes: bytes) -> ImageModerationResult:
        return ImageModerationResult(is_flagged=False, confidence=0.0, categories=[])


# TODO: пример реальной интеграции (AWS Rekognition), потребует boto3 и credentials:
#
# class RekognitionImageModerationProvider(ImageModerationProvider):
#     def __init__(self, client):
#         self._client = client
#
#     async def check_image(self, file_bytes: bytes) -> ImageModerationResult:
#         response = self._client.detect_moderation_labels(Image={"Bytes": file_bytes})
#         labels = response.get("ModerationLabels", [])
#         is_flagged = any(l["Confidence"] >= 80 for l in labels)
#         return ImageModerationResult(
#             is_flagged=is_flagged,
#             confidence=max((l["Confidence"] / 100 for l in labels), default=0.0),
#             categories=[l["Name"] for l in labels],
#         )


_provider: ImageModerationProvider = StubImageModerationProvider()


def get_image_moderation_provider() -> ImageModerationProvider:
    return _provider
