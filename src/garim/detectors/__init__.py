"""항목별 검출기. 순서가 곧 우선순위다."""

from garim.detectors.account import AccountDetector
from garim.detectors.base import Detector
from garim.detectors.card import CardDetector
from garim.detectors.driver_license import DriverLicenseDetector
from garim.detectors.email import EmailDetector
from garim.detectors.passport import PassportDetector
from garim.detectors.phone import PhoneDetector
from garim.detectors.private_ip import PrivateIpDetector
from garim.detectors.rrn import RrnDetector
from garim.detectors.secret import SecretDetector

DETECTORS: tuple[Detector, ...] = (
    SecretDetector(),
    EmailDetector(),
    RrnDetector(),
    CardDetector(),
    PhoneDetector(),
    DriverLicenseDetector(),
    PassportDetector(),
    AccountDetector(),
    PrivateIpDetector(),
)
