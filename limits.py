"""Fail-closed resource and subscription guard (stdlib, macOS).

Usage::
    guard = LimitsMonitor('.')
    guard.check()  # mandatory immediately before any workload/operation
    stop_watch = guard.start_watch(on_stop)  # callback must cancel ongoing work
    try:
        guard.check()  # repeat before dispatching every operation
        ...
    finally:
        stop_watch.set()

RAM is free + inactive + speculative VM pages (no double-counted purgeable
pages); disk is available bytes on the actual output filesystem. All Codex
quota buckets and both windows are checked. A missing, malformed, stale or
failed reading stops work. Errors latch for this monitor's lifetime; manual
resume means explicitly constructing a new monitor. No automatic reset/retry within an instance. A supervisor may pause and retry
unavailable readings using a new instance; exhaustion/resource stops need user
resume. Quota refresh defaults to 45 seconds for local-only workloads.

Quota reads use only initialize and account/rateLimits/read; paid-credit and
banked-reset APIs are never called. This guard cannot make another process
subscription-only: the caller must dispatch only through its subscription
session and cancel operations when on_stop runs. Reads cannot reserve quota;
concurrent clients/server reporting delay remain an unavoidable race.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import threading
import time
from typing import Callable

GIB = 1024 ** 3


class LimitsExceeded(RuntimeError):
    """Safe reason plus status: unavailable, exhausted, or resource.

    Only unavailable is eligible for supervisor pause/retry with a new monitor.
    Exhausted/resource require explicit user resume after fixing the condition.
    """
    def __init__(self, reason: str, status: str = 'unavailable'):
        super().__init__(reason)
        self.status = status


def available_memory_bytes() -> int:
    """Conservative reclaimable RAM on macOS; intentionally not free alone."""
    result = subprocess.run(['vm_stat'], capture_output=True, text=True,
                            timeout=2, check=True)
    match = re.search(r'page size of (\d+) bytes', result.stdout)
    if not match:
        raise ValueError('VM page size unavailable')
    counts = []
    for name in ('free', 'inactive', 'speculative'):
        match_count = re.search(r'^Pages ' + name + r':\s*(\d+)\.',
                                result.stdout, re.MULTILINE)
        if not match_count:
            raise ValueError('VM page count unavailable')
        counts.append(int(match_count.group(1)))
    return int(match.group(1)) * sum(counts)


def available_disk_bytes(path: str | Path) -> int:
    """Caller must provide the existing directory receiving workload outputs."""
    return shutil.disk_usage(path).free


def _number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def validate_quota(result: dict, *, dispatch_headroom_percent: float = 0) -> None:
    """Validate all returned buckets; never retain credit balances or tokens."""
    if not isinstance(result, dict) or not isinstance(result.get('rateLimits'), dict):
        raise LimitsExceeded('Subscription quota unavailable')
    buckets = [result['rateLimits']]
    others = result.get('rateLimitsByLimitId')
    if others is not None:
        if not isinstance(others, dict):
            raise LimitsExceeded('Subscription quota malformed')
        buckets.extend(others.values())
    supported_plans = {'free', 'go', 'plus', 'pro', 'prolite', 'team',
                       'business', 'enterprise', 'edu'}
    for bucket in buckets:
        if not isinstance(bucket, dict):
            raise LimitsExceeded('Subscription quota malformed')
        if bucket.get('planType') not in supported_plans:
            raise LimitsExceeded('Subscription plan unavailable or usage-based')
        if bucket.get('rateLimitReachedType') is not None:
            raise LimitsExceeded('Subscription quota reached', 'exhausted')
        if bucket.get('spendControlReached') is True:
            raise LimitsExceeded('Subscription spend control reached', 'exhausted')
        windows = [bucket.get(key) for key in ('primary', 'secondary')]
        if not any(window is not None for window in windows):
            raise LimitsExceeded('Subscription quota windows unavailable')
        for window in windows:
            if window is None:
                continue
            if not isinstance(window, dict) or not _number(window.get('usedPercent')):
                raise LimitsExceeded('Subscription quota malformed')
            used = window['usedPercent']
            if used < 0:
                raise LimitsExceeded('Subscription quota malformed')
            if used >= 100:
                raise LimitsExceeded('Subscription quota exhausted', 'exhausted')
            if dispatch_headroom_percent and 100-used <= dispatch_headroom_percent:
                raise LimitsExceeded('Included window has insufficient headroom for another unattended reading', 'dispatch_hold')
        individual = bucket.get('individualLimit')
        if individual is not None:
            if not isinstance(individual, dict) or not _number(individual.get('remainingPercent')):
                raise LimitsExceeded('Individual quota malformed')
            if individual['remainingPercent'] <= 0:
                raise LimitsExceeded('Individual quota exhausted', 'exhausted')
            if dispatch_headroom_percent and individual['remainingPercent'] <= dispatch_headroom_percent:
                raise LimitsExceeded('Individual subscription allowance near its limit', 'dispatch_hold')


def read_subscription_quota(timeout: float = 4.0, codex: str = 'codex', *, dispatch_headroom_percent: float = 0) -> None:
    """Read and validate quota over stdio. No secrets/raw errors leave here."""
    proc = None
    try:
        proc = subprocess.Popen([codex, 'app-server', '--stdio'],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
        def send(message):
            proc.stdin.write(json.dumps(message).encode() + b'\n')
            proc.stdin.flush()
        send({'id': 1, 'method': 'initialize', 'params': {
            'clientInfo': {'name': 'story-library-limits', 'version': '1.0'},
            'capabilities': {'experimentalApi': True}}})
        deadline = time.monotonic() + timeout
        buffer = b''
        while time.monotonic() < deadline:
            ready, _, _ = select.select([proc.stdout], [], [], max(0, deadline-time.monotonic()))
            if not ready:
                break
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                break
            buffer += chunk
            if len(buffer) > 2 * 1024 * 1024:
                raise LimitsExceeded('Subscription quota response oversized')
            while b'\n' in buffer:
                line, buffer = buffer.split(b'\n', 1)
                message = json.loads(line)
                if not isinstance(message, dict):
                    raise LimitsExceeded('Subscription quota malformed')
                if message.get('id') in (1, 2) and 'error' in message:
                    raise LimitsExceeded('Subscription quota request failed')
                if message.get('id') == 1:
                    send({'method': 'initialized', 'params': {}})
                    send({'id': 2, 'method': 'account/rateLimits/read', 'params': {}})
                elif message.get('id') == 2:
                    validate_quota(message.get('result'),dispatch_headroom_percent=dispatch_headroom_percent)
                    return
        raise LimitsExceeded('Subscription quota read timed out')
    except LimitsExceeded:
        raise
    except Exception:
        raise LimitsExceeded('Subscription quota read failed') from None
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1)
            for stream in (proc.stdin, proc.stdout):
                if stream:
                    stream.close()


class LimitsMonitor:
    """Thread-safe latched guard; check raises LimitsExceeded on any failure.

    start_watch requires a successful check first. Resource polling is separate
    from the quota reader, so a slow quota subprocess cannot hide low memory or
    disk during long operations. Callback fires once and receives a safe reason.
    Keep monitor/workload in a supervising process; kill child process groups in
    the callback. A Python thread cannot forcibly interrupt arbitrary operations.
    """
    def __init__(self, output_dir: str | Path, *, minimum_bytes: int = GIB,
                 quota_ttl: float = 45.0, quota_timeout: float = 4.0,
                 memory_reader: Callable[[], int] = available_memory_bytes,
                 disk_reader: Callable[[Path], int] = available_disk_bytes,
                 quota_reader: Callable[[], None] | None = None):
        if minimum_bytes < GIB or not 0 < quota_ttl <= 60 or not 0 < quota_timeout <= 10:
            raise ValueError('Unsafe guard thresholds or refresh interval')
        self.output_dir = Path(output_dir).resolve(strict=True)
        if not self.output_dir.is_dir():
            raise ValueError('Output directory required')
        self.minimum_bytes = minimum_bytes
        self.quota_ttl = quota_ttl
        self.quota_timeout = quota_timeout
        self._memory_reader = memory_reader
        self._disk_reader = disk_reader
        self._quota_reader = quota_reader or (lambda: read_subscription_quota(quota_timeout))
        self._lock = threading.RLock()
        self._quota_lock = threading.Lock()
        self._last_quota = None
        self._reason = None
        self._status = None
        self._watch_started = False

    @property
    def stopped_reason(self) -> str | None:
        with self._lock:
            return self._reason

    @property
    def stopped_status(self) -> str | None:
        with self._lock:
            return self._status

    def _fail(self, reason: str, status: str = 'unavailable'):
        with self._lock:
            if self._reason is None:
                self._reason = reason
                self._status = status
            raise LimitsExceeded(self._reason, self._status)

    def _local(self):
        if self.stopped_reason:
            raise LimitsExceeded(self.stopped_reason, self.stopped_status)
        try:
            ram = self._memory_reader()
            disk = self._disk_reader(self.output_dir)
            if any(not _number(v) or v < 0 for v in (ram, disk)):
                raise ValueError('Invalid resource reading')
        except Exception:
            self._fail('RAM or disk reading unavailable')
        if ram < self.minimum_bytes:
            self._fail(f'Available RAM {ram} bytes below 1 GiB safety threshold', 'resource')
        if disk < self.minimum_bytes:
            self._fail(f'Available disk {disk} bytes below 1 GiB safety threshold', 'resource')

    def _refresh_quota(self):
        with self._quota_lock:
            if self.stopped_reason:
                raise LimitsExceeded(self.stopped_reason, self.stopped_status)
            if self._last_quota is not None and time.monotonic()-self._last_quota < self.quota_ttl:
                return
            try:
                self._quota_reader()
            except LimitsExceeded as error:
                self._fail(str(error), error.status)
            except Exception:
                self._fail('Subscription quota read failed')
            with self._lock:
                self._last_quota = time.monotonic()

    def check(self) -> None:
        self._local()
        self._refresh_quota()
        self._local()  # quota I/O may have taken time

    def start_watch(self, on_stop: Callable[[str], None], *, interval: float = 1.0) -> threading.Event:
        if not 0 < interval <= 1:
            raise ValueError('Resource polling must be at least once per second')
        self.check()
        with self._lock:
            if self._watch_started:
                raise ValueError('Watch already started')
            self._watch_started = True
        stopped = threading.Event()
        def quotas():
            while not stopped.wait(min(interval, self.quota_ttl)):
                try:
                    self._refresh_quota()
                except LimitsExceeded:
                    return  # local watcher dispatches callback exactly once
        def local():
            while not stopped.is_set():
                try:
                    self._local()
                    if self._last_quota is None or time.monotonic()-self._last_quota > self.quota_ttl + self.quota_timeout:
                        self._fail('Subscription quota stale')
                except LimitsExceeded as error:
                    stopped.set()
                    on_stop(str(error))
                    return
                stopped.wait(interval)
        threading.Thread(target=quotas, name='subscription-guard', daemon=True).start()
        threading.Thread(target=local, name='resource-guard', daemon=True).start()
        return stopped
