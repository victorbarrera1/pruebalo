"""Re-export the demo project so the tests and ``pruebalo demo`` stay in sync."""

from pruebalo.demo import BASE, FINDINGS, HEAD

__all__ = ["BASE", "FINDINGS", "HEAD"]
