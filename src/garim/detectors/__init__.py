"""항목별 검출기. 순서가 곧 우선순위다."""

from garim.detectors.account import AccountDetector
from garim.detectors.base import Detector
from garim.detectors.card import CardDetector
from garim.detectors.phone import PhoneDetector
from garim.detectors.rrn import RrnDetector

DETECTORS: tuple[Detector, ...] = (
    RrnDetector(),
    CardDetector(),
    PhoneDetector(),
    AccountDetector(),
)
