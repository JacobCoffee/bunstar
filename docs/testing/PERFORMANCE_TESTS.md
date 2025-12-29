# BunStar Performance & Benchmark Testing

## Overview

Performance testing validates that BunStar maintains Bun's native performance advantages while providing a Pythonic interface. This document covers benchmark design, regression detection, and continuous performance monitoring.

---

## Table of Contents

1. [Performance Testing Philosophy](#performance-testing-philosophy)
2. [Benchmark Categories](#benchmark-categories)
3. [Baseline Establishment](#baseline-establishment)
4. [Benchmark Implementation](#benchmark-implementation)
5. [Regression Detection](#regression-detection)
6. [Stress Testing](#stress-testing)
7. [Memory Profiling](#memory-profiling)
8. [CI/CD Integration](#cicd-integration)

---

## Performance Testing Philosophy

### Goals

1. **Validate Wrapper Overhead**: Ensure BunStar adds minimal overhead vs raw Bun
2. **Detect Regressions**: Catch performance degradations before release
3. **Establish Baselines**: Create reliable performance baselines for comparison
4. **Stress Test**: Verify behavior under high load conditions

### Key Metrics

| Metric | Description | Target |
|--------|-------------|--------|
| Latency (p50) | Median response time | < 5ms for simple queries |
| Latency (p99) | 99th percentile response time | < 50ms |
| Throughput | Operations per second | > 10,000 ops/s |
| Memory | Peak memory usage | < 100MB for typical workloads |
| Overhead | BunStar vs raw Bun | < 10% degradation |

---

## Benchmark Categories

### 1. Database Benchmarks

- **Query Execution**: Simple SELECT, complex JOINs, aggregations
- **Insert Performance**: Single inserts, bulk inserts
- **Transaction Overhead**: Transaction begin/commit latency
- **Connection Pool**: Pool acquisition time, throughput under contention

### 2. S3 Benchmarks

- **Upload Performance**: Various file sizes (1KB to 100MB)
- **Download Performance**: Streaming vs buffered
- **List Operations**: Large bucket listing performance
- **Presigned URL Generation**: URL generation latency

### 3. Bun Runtime Benchmarks

- **Script Execution**: Startup time, execution time
- **IPC Overhead**: Python to Bun communication latency
- **Concurrent Execution**: Parallel script execution

### 4. Litestar Integration Benchmarks

- **Request Handling**: Full request/response cycle
- **Dependency Injection**: DI overhead measurement
- **Middleware**: Middleware chain performance

---

## Baseline Establishment

### Baseline Configuration

```python
# tests/performance/baselines/baseline_config.py
"""Performance baseline configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json


@dataclass
class PerformanceBaseline:
    """Performance baseline for a specific benchmark."""

    name: str
    metric: str  # "latency_p50", "latency_p99", "throughput", "memory"
    value: float
    unit: str
    tolerance_percent: float = 10.0  # Allowed deviation
    created_at: str = ""
    environment: dict = None

    def is_regression(self, measured: float) -> bool:
        """Check if measured value is a regression."""
        if self.metric in ("latency_p50", "latency_p99", "memory"):
            # Higher is worse
            threshold = self.value * (1 + self.tolerance_percent / 100)
            return measured > threshold
        else:
            # Higher is better (throughput)
            threshold = self.value * (1 - self.tolerance_percent / 100)
            return measured < threshold


class BaselineManager:
    """Manages performance baselines."""

    def __init__(self, baseline_file: Path):
        self.baseline_file = baseline_file
        self.baselines: dict[str, PerformanceBaseline] = {}
        self._load()

    def _load(self) -> None:
        """Load baselines from file."""
        if self.baseline_file.exists():
            data = json.loads(self.baseline_file.read_text())
            for name, baseline_data in data.items():
                self.baselines[name] = PerformanceBaseline(**baseline_data)

    def save(self) -> None:
        """Save baselines to file."""
        data = {
            name: {
                "name": b.name,
                "metric": b.metric,
                "value": b.value,
                "unit": b.unit,
                "tolerance_percent": b.tolerance_percent,
                "created_at": b.created_at,
                "environment": b.environment,
            }
            for name, b in self.baselines.items()
        }
        self.baseline_file.write_text(json.dumps(data, indent=2))

    def get(self, name: str) -> PerformanceBaseline | None:
        """Get baseline by name."""
        return self.baselines.get(name)

    def update(self, baseline: PerformanceBaseline) -> None:
        """Update or create a baseline."""
        self.baselines[baseline.name] = baseline
        self.save()

    def check_regression(self, name: str, measured: float) -> tuple[bool, str]:
        """Check if a measurement is a regression."""
        baseline = self.get(name)
        if baseline is None:
            return False, f"No baseline found for {name}"

        is_regression = baseline.is_regression(measured)
        if is_regression:
            diff = abs(measured - baseline.value) / baseline.value * 100
            return True, (
                f"Regression detected: {name} "
                f"(baseline: {baseline.value:.2f}{baseline.unit}, "
                f"measured: {measured:.2f}{baseline.unit}, "
                f"diff: {diff:.1f}%)"
            )
        return False, "OK"
```

### Baseline Data Structure

```json
{
  "database_simple_select_p50": {
    "name": "database_simple_select_p50",
    "metric": "latency_p50",
    "value": 2.5,
    "unit": "ms",
    "tolerance_percent": 15.0,
    "created_at": "2024-01-15T12:00:00Z",
    "environment": {
      "python_version": "3.12.0",
      "bun_version": "1.2.0",
      "postgres_version": "16.0",
      "os": "linux",
      "cpu": "AMD EPYC 7B12"
    }
  },
  "database_bulk_insert_throughput": {
    "name": "database_bulk_insert_throughput",
    "metric": "throughput",
    "value": 15000,
    "unit": "ops/s",
    "tolerance_percent": 10.0,
    "created_at": "2024-01-15T12:00:00Z",
    "environment": {}
  }
}
```

---

## Benchmark Implementation

### Benchmark Fixtures

```python
# tests/performance/conftest.py
"""Performance test fixtures."""

from __future__ import annotations

import pytest
import time
import statistics
from pathlib import Path
from typing import Callable, Any, TypeVar
from dataclasses import dataclass
import asyncio

from tests.performance.baselines.baseline_config import (
    BaselineManager,
    PerformanceBaseline,
)


T = TypeVar("T")


@dataclass
class BenchmarkResult:
    """Result of a benchmark run."""

    name: str
    iterations: int
    total_time: float
    times: list[float]

    @property
    def mean(self) -> float:
        return statistics.mean(self.times)

    @property
    def median(self) -> float:
        return statistics.median(self.times)

    @property
    def std_dev(self) -> float:
        return statistics.stdev(self.times) if len(self.times) > 1 else 0

    @property
    def p50(self) -> float:
        return statistics.quantiles(self.times, n=100)[49]

    @property
    def p95(self) -> float:
        return statistics.quantiles(self.times, n=100)[94]

    @property
    def p99(self) -> float:
        return statistics.quantiles(self.times, n=100)[98]

    @property
    def throughput(self) -> float:
        """Operations per second."""
        return self.iterations / self.total_time

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "iterations": self.iterations,
            "total_time_s": self.total_time,
            "mean_ms": self.mean * 1000,
            "median_ms": self.median * 1000,
            "p50_ms": self.p50 * 1000,
            "p95_ms": self.p95 * 1000,
            "p99_ms": self.p99 * 1000,
            "std_dev_ms": self.std_dev * 1000,
            "throughput_ops": self.throughput,
        }


class Benchmarker:
    """Benchmark runner with statistics."""

    def __init__(self, warmup_iterations: int = 10, min_iterations: int = 100):
        self.warmup_iterations = warmup_iterations
        self.min_iterations = min_iterations

    def run(
        self,
        name: str,
        func: Callable[[], T],
        iterations: int | None = None,
    ) -> BenchmarkResult:
        """Run synchronous benchmark."""
        iters = iterations or self.min_iterations

        # Warmup
        for _ in range(self.warmup_iterations):
            func()

        # Benchmark
        times = []
        start_total = time.perf_counter()

        for _ in range(iters):
            start = time.perf_counter()
            func()
            end = time.perf_counter()
            times.append(end - start)

        end_total = time.perf_counter()

        return BenchmarkResult(
            name=name,
            iterations=iters,
            total_time=end_total - start_total,
            times=times,
        )

    async def run_async(
        self,
        name: str,
        func: Callable[[], Any],
        iterations: int | None = None,
    ) -> BenchmarkResult:
        """Run async benchmark."""
        iters = iterations or self.min_iterations

        # Warmup
        for _ in range(self.warmup_iterations):
            await func()

        # Benchmark
        times = []
        start_total = time.perf_counter()

        for _ in range(iters):
            start = time.perf_counter()
            await func()
            end = time.perf_counter()
            times.append(end - start)

        end_total = time.perf_counter()

        return BenchmarkResult(
            name=name,
            iterations=iters,
            total_time=end_total - start_total,
            times=times,
        )

    async def run_concurrent(
        self,
        name: str,
        func: Callable[[], Any],
        concurrency: int = 10,
        iterations: int | None = None,
    ) -> BenchmarkResult:
        """Run concurrent async benchmark."""
        iters = iterations or self.min_iterations
        iters_per_worker = iters // concurrency

        async def worker() -> list[float]:
            times = []
            for _ in range(iters_per_worker):
                start = time.perf_counter()
                await func()
                end = time.perf_counter()
                times.append(end - start)
            return times

        # Warmup
        for _ in range(self.warmup_iterations):
            await func()

        # Benchmark
        start_total = time.perf_counter()
        all_times = await asyncio.gather(*[worker() for _ in range(concurrency)])
        end_total = time.perf_counter()

        flat_times = [t for times in all_times for t in times]

        return BenchmarkResult(
            name=name,
            iterations=len(flat_times),
            total_time=end_total - start_total,
            times=flat_times,
        )


@pytest.fixture
def benchmarker() -> Benchmarker:
    """Benchmarker instance."""
    return Benchmarker(warmup_iterations=10, min_iterations=100)


@pytest.fixture
def baseline_manager() -> BaselineManager:
    """Baseline manager for performance tests."""
    baseline_file = Path(__file__).parent / "baselines" / "baselines.json"
    return BaselineManager(baseline_file)


@pytest.fixture
def assert_no_regression(baseline_manager: BaselineManager):
    """Fixture to assert no performance regression."""

    def _assert(name: str, result: BenchmarkResult, metric: str = "p50"):
        value = getattr(result, metric) * 1000  # Convert to ms
        is_regression, message = baseline_manager.check_regression(
            f"{name}_{metric}", value
        )
        if is_regression:
            pytest.fail(message)

    return _assert
```

### Database Benchmarks

```python
# tests/performance/benchmarks/bench_database.py
"""Database performance benchmarks."""

from __future__ import annotations

import pytest
from typing import Any

from bunstar.database import DatabaseClient
from tests.performance.conftest import Benchmarker, BenchmarkResult


@pytest.mark.performance
class TestDatabaseQueryBenchmarks:
    """Database query performance benchmarks."""

    async def test_simple_select_performance(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
        assert_no_regression,
    ) -> None:
        """Benchmark simple SELECT query."""
        db = postgres_db_with_schema

        async def query():
            return await db.execute("SELECT 1 as test")

        result = await benchmarker.run_async("simple_select", query, iterations=1000)

        print(f"\nSimple SELECT benchmark:")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

        assert_no_regression("database_simple_select", result)

    async def test_parameterized_select_performance(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
        assert_no_regression,
    ) -> None:
        """Benchmark parameterized SELECT query."""
        db = postgres_db_with_schema

        # Insert test data
        for i in range(100):
            await db.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                [f"User{i}", f"user{i}@example.com", 20 + i]
            )

        async def query():
            return await db.execute(
                "SELECT * FROM users WHERE age > $1 AND age < $2",
                [30, 50]
            )

        result = await benchmarker.run_async(
            "parameterized_select", query, iterations=500
        )

        print(f"\nParameterized SELECT benchmark:")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

        assert_no_regression("database_parameterized_select", result)

    async def test_complex_join_performance(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
        assert_no_regression,
    ) -> None:
        """Benchmark complex JOIN query."""
        db = postgres_db_with_schema

        # Setup: Create orders table and data
        await db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id SERIAL PRIMARY KEY,
                user_id INT REFERENCES users(id),
                total DECIMAL(10,2),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Insert test data
        for i in range(50):
            await db.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                [f"User{i}", f"user{i}@example.com", 20 + i]
            )

        users = await db.execute("SELECT id FROM users")
        for user in users:
            for j in range(5):
                await db.execute(
                    "INSERT INTO orders (user_id, total) VALUES ($1, $2)",
                    [user["id"], 10.0 * (j + 1)]
                )

        async def query():
            return await db.execute("""
                SELECT u.name, COUNT(o.id) as order_count, SUM(o.total) as total_spent
                FROM users u
                LEFT JOIN orders o ON u.id = o.user_id
                GROUP BY u.id, u.name
                HAVING COUNT(o.id) > 0
                ORDER BY total_spent DESC
                LIMIT 10
            """)

        result = await benchmarker.run_async("complex_join", query, iterations=200)

        print(f"\nComplex JOIN benchmark:")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

        assert_no_regression("database_complex_join", result)


@pytest.mark.performance
class TestDatabaseInsertBenchmarks:
    """Database insert performance benchmarks."""

    async def test_single_insert_performance(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
        assert_no_regression,
    ) -> None:
        """Benchmark single INSERT."""
        db = postgres_db_with_schema
        counter = [0]

        async def insert():
            counter[0] += 1
            await db.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                [f"User{counter[0]}", f"user{counter[0]}@example.com", 25]
            )

        result = await benchmarker.run_async("single_insert", insert, iterations=500)

        print(f"\nSingle INSERT benchmark:")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

        assert_no_regression("database_single_insert", result)

    async def test_bulk_insert_performance(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
        assert_no_regression,
    ) -> None:
        """Benchmark bulk INSERT."""
        db = postgres_db_with_schema
        batch_counter = [0]

        async def bulk_insert():
            batch_counter[0] += 1
            batch = [
                (f"BulkUser{batch_counter[0]}_{i}",
                 f"bulk{batch_counter[0]}_{i}@example.com", 20 + i)
                for i in range(100)
            ]
            await db.execute_many(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                batch
            )

        result = await benchmarker.run_async("bulk_insert", bulk_insert, iterations=50)

        # Calculate rows per second
        rows_per_second = (result.iterations * 100) / result.total_time

        print(f"\nBulk INSERT benchmark (100 rows per batch):")
        print(f"  p50: {result.p50 * 1000:.3f}ms per batch")
        print(f"  p99: {result.p99 * 1000:.3f}ms per batch")
        print(f"  throughput: {rows_per_second:.0f} rows/s")

        assert_no_regression("database_bulk_insert", result)


@pytest.mark.performance
class TestConnectionPoolBenchmarks:
    """Connection pool performance benchmarks."""

    async def test_pool_acquisition_performance(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Benchmark connection acquisition from pool."""
        db = postgres_db_with_schema

        async def acquire_and_release():
            async with db.connection() as conn:
                await conn.execute("SELECT 1")

        result = await benchmarker.run_async(
            "pool_acquisition", acquire_and_release, iterations=500
        )

        print(f"\nPool acquisition benchmark:")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

    async def test_concurrent_pool_contention(
        self,
        benchmarker: Benchmarker,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Benchmark pool under contention."""
        db = postgres_db_with_schema

        async def query():
            return await db.execute("SELECT pg_sleep(0.001), 1 as test")

        result = await benchmarker.run_concurrent(
            "pool_contention",
            query,
            concurrency=20,  # More than typical pool size
            iterations=200,
        )

        print(f"\nPool contention benchmark (20 concurrent):")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")
```

### S3 Benchmarks

```python
# tests/performance/benchmarks/bench_s3.py
"""S3 performance benchmarks."""

from __future__ import annotations

import pytest
import io
from typing import Any

from bunstar.s3 import S3Client
from tests.performance.conftest import Benchmarker, BenchmarkResult


@pytest.mark.performance
@pytest.mark.s3
class TestS3UploadBenchmarks:
    """S3 upload performance benchmarks."""

    @pytest.mark.parametrize("size_kb", [1, 10, 100, 1000])
    async def test_upload_performance_by_size(
        self,
        benchmarker: Benchmarker,
        s3_client: S3Client,
        size_kb: int,
        assert_no_regression,
    ) -> None:
        """Benchmark upload performance for various file sizes."""
        content = b"x" * (size_kb * 1024)
        counter = [0]

        async def upload():
            counter[0] += 1
            await s3_client.upload(
                key=f"bench/upload_{size_kb}kb_{counter[0]}.dat",
                body=content,
            )

        iterations = max(10, 100 // size_kb)  # Fewer iterations for larger files
        result = await benchmarker.run_async(
            f"s3_upload_{size_kb}kb", upload, iterations=iterations
        )

        throughput_mbps = (size_kb / 1024) / result.mean

        print(f"\nS3 upload benchmark ({size_kb}KB):")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {throughput_mbps:.2f} MB/s")

        assert_no_regression(f"s3_upload_{size_kb}kb", result)

    async def test_concurrent_upload_performance(
        self,
        benchmarker: Benchmarker,
        s3_client: S3Client,
    ) -> None:
        """Benchmark concurrent upload performance."""
        content = b"x" * (10 * 1024)  # 10KB
        counter = [0]

        async def upload():
            counter[0] += 1
            await s3_client.upload(
                key=f"bench/concurrent_{counter[0]}.dat",
                body=content,
            )

        result = await benchmarker.run_concurrent(
            "s3_concurrent_upload",
            upload,
            concurrency=10,
            iterations=100,
        )

        print(f"\nS3 concurrent upload benchmark (10 concurrent):")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")


@pytest.mark.performance
@pytest.mark.s3
class TestS3DownloadBenchmarks:
    """S3 download performance benchmarks."""

    @pytest.mark.parametrize("size_kb", [1, 10, 100, 1000])
    async def test_download_performance_by_size(
        self,
        benchmarker: Benchmarker,
        s3_client: S3Client,
        size_kb: int,
        assert_no_regression,
    ) -> None:
        """Benchmark download performance for various file sizes."""
        # Upload test file first
        content = b"x" * (size_kb * 1024)
        key = f"bench/download_{size_kb}kb.dat"
        await s3_client.upload(key=key, body=content)

        async def download():
            return await s3_client.download(key)

        iterations = max(10, 100 // size_kb)
        result = await benchmarker.run_async(
            f"s3_download_{size_kb}kb", download, iterations=iterations
        )

        throughput_mbps = (size_kb / 1024) / result.mean

        print(f"\nS3 download benchmark ({size_kb}KB):")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {throughput_mbps:.2f} MB/s")

        assert_no_regression(f"s3_download_{size_kb}kb", result)


@pytest.mark.performance
@pytest.mark.s3
class TestS3ListBenchmarks:
    """S3 list operation benchmarks."""

    async def test_list_performance(
        self,
        benchmarker: Benchmarker,
        s3_client: S3Client,
        assert_no_regression,
    ) -> None:
        """Benchmark list operation performance."""
        # Create test objects
        for i in range(100):
            await s3_client.upload(
                key=f"bench/list/file_{i:04d}.txt",
                body=f"Content {i}".encode(),
            )

        async def list_objects():
            return await s3_client.list("bench/list/")

        result = await benchmarker.run_async("s3_list", list_objects, iterations=100)

        print(f"\nS3 list benchmark (100 objects):")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

        assert_no_regression("s3_list", result)

    async def test_presigned_url_generation_performance(
        self,
        benchmarker: Benchmarker,
        s3_client: S3Client,
        assert_no_regression,
    ) -> None:
        """Benchmark presigned URL generation."""
        # Create a test object
        await s3_client.upload(key="bench/presigned.txt", body=b"test")

        async def generate_url():
            return await s3_client.presigned_download_url(
                key="bench/presigned.txt",
                expires_in=3600,
            )

        result = await benchmarker.run_async(
            "s3_presigned_url", generate_url, iterations=500
        )

        print(f"\nS3 presigned URL generation benchmark:")
        print(f"  p50: {result.p50 * 1000:.3f}ms")
        print(f"  p99: {result.p99 * 1000:.3f}ms")
        print(f"  throughput: {result.throughput:.0f} ops/s")

        assert_no_regression("s3_presigned_url", result)
```

---

## Stress Testing

```python
# tests/performance/stress/test_stress.py
"""Stress tests for BunStar components."""

from __future__ import annotations

import pytest
import asyncio
from typing import Any

from bunstar.database import DatabaseClient
from bunstar.s3 import S3Client


@pytest.mark.stress
class TestDatabaseStress:
    """Database stress tests."""

    async def test_sustained_high_load(
        self,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Test sustained high query load."""
        db = postgres_db_with_schema
        duration_seconds = 30
        concurrency = 50

        # Metrics
        total_queries = 0
        errors = 0
        start_time = asyncio.get_event_loop().time()

        async def worker():
            nonlocal total_queries, errors
            while asyncio.get_event_loop().time() - start_time < duration_seconds:
                try:
                    await db.execute("SELECT 1")
                    total_queries += 1
                except Exception:
                    errors += 1
                await asyncio.sleep(0.001)  # Small delay to prevent CPU saturation

        # Run workers
        await asyncio.gather(*[worker() for _ in range(concurrency)])

        # Report
        elapsed = asyncio.get_event_loop().time() - start_time
        qps = total_queries / elapsed
        error_rate = errors / (total_queries + errors) * 100

        print(f"\nSustained load test ({duration_seconds}s, {concurrency} workers):")
        print(f"  Total queries: {total_queries}")
        print(f"  QPS: {qps:.0f}")
        print(f"  Errors: {errors} ({error_rate:.2f}%)")

        assert error_rate < 1.0, f"Error rate too high: {error_rate:.2f}%"

    async def test_connection_pool_exhaustion_recovery(
        self,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Test recovery from pool exhaustion."""
        db = postgres_db_with_schema
        pool_size = 10
        concurrency = pool_size * 3  # Exceed pool size

        async def slow_query():
            await db.execute("SELECT pg_sleep(0.1)")
            return True

        # Should handle gracefully even when exceeding pool
        results = await asyncio.gather(
            *[slow_query() for _ in range(concurrency)],
            return_exceptions=True,
        )

        successes = sum(1 for r in results if r is True)
        failures = sum(1 for r in results if isinstance(r, Exception))

        print(f"\nPool exhaustion test ({concurrency} concurrent, pool={pool_size}):")
        print(f"  Successes: {successes}")
        print(f"  Failures: {failures}")

        # All should eventually succeed (with waits)
        assert successes == concurrency


@pytest.mark.stress
class TestS3Stress:
    """S3 stress tests."""

    async def test_large_file_upload(
        self,
        s3_client: S3Client,
    ) -> None:
        """Test large file upload (100MB)."""
        size_mb = 100
        content = b"x" * (size_mb * 1024 * 1024)

        import time
        start = time.perf_counter()

        result = await s3_client.upload(
            key="stress/large_file.dat",
            body=content,
        )

        elapsed = time.perf_counter() - start
        throughput_mbps = size_mb / elapsed

        print(f"\nLarge file upload ({size_mb}MB):")
        print(f"  Time: {elapsed:.2f}s")
        print(f"  Throughput: {throughput_mbps:.2f} MB/s")

        assert result.size == len(content)

    async def test_many_small_files(
        self,
        s3_client: S3Client,
    ) -> None:
        """Test uploading many small files."""
        file_count = 1000
        content = b"Small file content"

        import time
        start = time.perf_counter()

        async def upload(i: int):
            await s3_client.upload(
                key=f"stress/small/file_{i:06d}.txt",
                body=content,
            )

        await asyncio.gather(*[upload(i) for i in range(file_count)])

        elapsed = time.perf_counter() - start
        files_per_second = file_count / elapsed

        print(f"\nMany small files ({file_count} files):")
        print(f"  Time: {elapsed:.2f}s")
        print(f"  Throughput: {files_per_second:.0f} files/s")

        assert elapsed < 60, "Upload took too long"
```

---

## Memory Profiling

```python
# tests/performance/memory/test_memory.py
"""Memory profiling tests."""

from __future__ import annotations

import pytest
import tracemalloc
import gc
from typing import Any

from bunstar.database import DatabaseClient
from bunstar.s3 import S3Client


@pytest.mark.memory
class TestMemoryUsage:
    """Memory usage tests."""

    async def test_query_memory_footprint(
        self,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Test memory footprint of query operations."""
        db = postgres_db_with_schema

        # Insert test data
        for i in range(1000):
            await db.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                [f"User{i}", f"user{i}@example.com", 25]
            )

        gc.collect()
        tracemalloc.start()

        # Execute many queries
        for _ in range(100):
            result = await db.execute("SELECT * FROM users LIMIT 100")
            del result

        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        print(f"\nQuery memory footprint:")
        print(f"  Current: {current / 1024 / 1024:.2f} MB")
        print(f"  Peak: {peak / 1024 / 1024:.2f} MB")

        assert peak < 50 * 1024 * 1024, f"Peak memory too high: {peak / 1024 / 1024:.2f} MB"

    async def test_no_memory_leak_on_repeated_queries(
        self,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Test for memory leaks on repeated queries."""
        db = postgres_db_with_schema

        gc.collect()
        tracemalloc.start()
        initial = tracemalloc.get_traced_memory()[0]

        # Execute many queries
        for batch in range(10):
            for _ in range(100):
                await db.execute("SELECT 1")
            gc.collect()

        final = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()

        growth = (final - initial) / 1024 / 1024  # MB

        print(f"\nMemory growth over 1000 queries:")
        print(f"  Initial: {initial / 1024 / 1024:.2f} MB")
        print(f"  Final: {final / 1024 / 1024:.2f} MB")
        print(f"  Growth: {growth:.2f} MB")

        assert growth < 10, f"Memory growth too high: {growth:.2f} MB"

    async def test_large_result_set_memory(
        self,
        postgres_db_with_schema: DatabaseClient,
    ) -> None:
        """Test memory usage with large result sets."""
        db = postgres_db_with_schema

        # Insert large amount of data
        for i in range(10000):
            await db.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                [f"User{i}", f"user{i}@example.com", 25]
            )

        gc.collect()
        tracemalloc.start()

        # Fetch all data
        result = await db.execute("SELECT * FROM users")

        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        rows = len(result)
        bytes_per_row = peak / rows

        print(f"\nLarge result set memory ({rows} rows):")
        print(f"  Peak: {peak / 1024 / 1024:.2f} MB")
        print(f"  Bytes per row: {bytes_per_row:.0f}")

        # Result set should not use excessive memory
        assert peak < 100 * 1024 * 1024, f"Peak memory too high: {peak / 1024 / 1024:.2f} MB"
```

---

## CI/CD Integration

### GitHub Actions Workflow

```yaml
# .github/workflows/performance.yml
name: Performance Tests

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  schedule:
    - cron: "0 2 * * *"  # Nightly at 2 AM

jobs:
  benchmark:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: bunstar_test
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: bunstar_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

      localstack:
        image: localstack/localstack:3.0
        ports:
          - 4566:4566
        env:
          SERVICES: s3
          DEFAULT_REGION: us-east-1

    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Setup Bun
        uses: oven-sh/setup-bun@v1
        with:
          bun-version: latest

      - name: Install dependencies
        run: |
          pip install -e ".[test]"

      - name: Wait for services
        run: |
          ./scripts/wait-for-services.sh

      - name: Run benchmarks
        run: |
          pytest tests/performance \
            -v \
            --benchmark-json=benchmark-results.json \
            --benchmark-compare

      - name: Upload benchmark results
        uses: actions/upload-artifact@v4
        with:
          name: benchmark-results
          path: benchmark-results.json

      - name: Check for regressions
        run: |
          python scripts/check_performance_regression.py \
            --results benchmark-results.json \
            --baseline tests/performance/baselines/baselines.json \
            --threshold 15

      - name: Comment on PR with results
        if: github.event_name == 'pull_request'
        uses: actions/github-script@v7
        with:
          script: |
            const fs = require('fs');
            const results = JSON.parse(fs.readFileSync('benchmark-results.json'));

            let comment = '## Performance Benchmark Results\n\n';
            comment += '| Benchmark | p50 (ms) | p99 (ms) | Throughput |\n';
            comment += '|-----------|----------|----------|------------|\n';

            for (const bench of results.benchmarks) {
              comment += `| ${bench.name} | ${bench.stats.median.toFixed(2)} | ${bench.stats.q99.toFixed(2)} | ${bench.stats.ops.toFixed(0)} ops/s |\n`;
            }

            github.rest.issues.createComment({
              issue_number: context.issue.number,
              owner: context.repo.owner,
              repo: context.repo.repo,
              body: comment
            });
```

### Regression Check Script

```python
#!/usr/bin/env python
# scripts/check_performance_regression.py
"""Check for performance regressions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", required=True, help="Benchmark results JSON")
    parser.add_argument("--baseline", required=True, help="Baseline JSON")
    parser.add_argument("--threshold", type=float, default=10.0, help="Regression threshold %")
    args = parser.parse_args()

    results = json.loads(Path(args.results).read_text())
    baselines = json.loads(Path(args.baseline).read_text())

    regressions = []

    for bench in results.get("benchmarks", []):
        name = bench["name"]
        measured_p50 = bench["stats"]["median"] * 1000  # Convert to ms

        baseline_key = f"{name}_p50"
        if baseline_key in baselines:
            baseline = baselines[baseline_key]
            baseline_value = baseline["value"]
            threshold = baseline_value * (1 + args.threshold / 100)

            if measured_p50 > threshold:
                diff = (measured_p50 - baseline_value) / baseline_value * 100
                regressions.append({
                    "name": name,
                    "baseline": baseline_value,
                    "measured": measured_p50,
                    "diff_percent": diff,
                })

    if regressions:
        print("Performance regressions detected:")
        for reg in regressions:
            print(f"  - {reg['name']}: {reg['baseline']:.2f}ms -> {reg['measured']:.2f}ms (+{reg['diff_percent']:.1f}%)")
        sys.exit(1)
    else:
        print("No performance regressions detected.")
        sys.exit(0)


if __name__ == "__main__":
    main()
```

---

## Running Performance Tests

### Local Execution

```bash
# Run all performance tests
pytest tests/performance -v

# Run specific benchmark category
pytest tests/performance/benchmarks/bench_database.py -v

# Run with benchmark plugin output
pytest tests/performance --benchmark-only --benchmark-json=results.json

# Run stress tests
pytest tests/performance/stress -v --timeout=120

# Run memory tests
pytest tests/performance/memory -v

# Update baselines (after verifying new results are correct)
python scripts/update_baselines.py --results results.json
```

### Makefile Targets

```makefile
.PHONY: bench bench-db bench-s3 bench-stress bench-memory

bench:
	pytest tests/performance/benchmarks -v --benchmark-json=benchmark-results.json

bench-db:
	pytest tests/performance/benchmarks/bench_database.py -v

bench-s3:
	pytest tests/performance/benchmarks/bench_s3.py -v

bench-stress:
	pytest tests/performance/stress -v --timeout=300

bench-memory:
	pytest tests/performance/memory -v

bench-compare:
	pytest tests/performance/benchmarks -v --benchmark-compare
```
