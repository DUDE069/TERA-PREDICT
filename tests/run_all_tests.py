"""TERA-PREDICT Master End-to-End Test Suite.

Discovers and runs all test modules across:
1. Phase 1 — Physics Engine (tests/test_physics.py)
2. Phase 2 — Route Engine, Terrain Smoothing & Caching (tests/test_route_engine.py)
3. Phase 3 — Route Ahead Assistant & Lookahead Engine (tests/test_recommendations.py)
4. Phase 4 — Web Dashboard & Flask REST API (tests/test_api.py)
5. Phase 5 — Hardware Model Bridge & IoT Ingestion (tests/test_hardware.py)

Exits with code 0 on 100% success, non-zero on any failure.
"""

from __future__ import annotations
import os
import sys
import time
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def run_all_tests() -> int:
    print("=" * 70)
    print("        TERA-PREDICT — Master Automated Test Verification")
    print("=" * 70)
    print(f"[INFO] Python Interpreter: {sys.version}")
    print(f"[INFO] Working Directory: {PROJECT_ROOT}")
    print("[INFO] Discovering test suites...\n")

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Import test classes explicitly for guaranteed discovery order
    from tests.test_physics import TestEVPhysicsEngine
    from tests.test_route_engine import TestTerrainProcessing, TestRouteEngineAndCache
    from tests.test_recommendations import TestRouteAheadAssistant
    from tests.test_api import TestFlaskAPI
    from tests.test_hardware import TestHardwareBridge, TestHardwareRESTEndpoints
    from tests.test_loop_checkpoints import TestLoopEngineeringCheckpoints

    test_classes = [
        ("Phase 1: EV Physics Engine", TestEVPhysicsEngine),
        ("Phase 2A: Terrain Analysis & Resampling", TestTerrainProcessing),
        ("Phase 2B: Route Engine & Disk Cache", TestRouteEngineAndCache),
        ("Phase 3: Route Ahead Assistant", TestRouteAheadAssistant),
        ("Phase 4: Web Dashboard & REST APIs", TestFlaskAPI),
        ("Phase 5A: Hardware Bridge Unit Logic", TestHardwareBridge),
        ("Phase 5B: Hardware REST Telemetry Endpoints", TestHardwareRESTEndpoints),
        ("Phase 6: 7-Point Loop Engineering Checkpoints", TestLoopEngineeringCheckpoints),
    ]

    for label, cls in test_classes:
        sub_suite = loader.loadTestsFromTestCase(cls)
        print(f"  • Registered: {label} ({sub_suite.countTestCases()} test cases)")
        suite.addTests(sub_suite)

    total_tests = suite.countTestCases()
    print(f"\n[INFO] Total test cases to execute: {total_tests}")
    print("-" * 70)

    start_time = time.perf_counter()
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    elapsed = time.perf_counter() - start_time

    print("=" * 70)
    print("                   TEST EXECUTION SUMMARY")
    print("=" * 70)
    print(f"Total Tests Run: {result.testsRun}")
    print(f"Successes:      {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"Failures:       {len(result.failures)}")
    print(f"Errors:         {len(result.errors)}")
    print(f"Execution Time: {elapsed:.3f} seconds")
    print("=" * 70)

    if result.wasSuccessful():
        print("\n>>> ALL TESTS PASSED SUCCESSFULLY (ZERO ERRORS) <<<\n")
        return 0
    else:
        print("\n>>> SOME TESTS FAILED <<<\n")
        return 1


if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)
