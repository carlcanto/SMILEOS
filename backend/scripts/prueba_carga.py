"""Prueba de carga de la API con la mezcla de consultas de un día de clínica.

Simula a varias personas usando el sistema a la vez (recepción buscando pacientes, viendo
la agenda y la cuenta de un paciente) y mide cuánto tarda cada operación.

    uv run python scripts/prueba_carga.py --url http://127.0.0.1:8001 \\
        --email admin@ejemplo.com --password '...' --usuarios 10 --segundos 60 --sembrar 2000

--sembrar N crea pacientes de prueba hasta que haya N (solo en una base de prueba, nunca en
la de la clínica). Termina con código 1 si el p95 supera --p95-max-ms o si más del 1 % de las
peticiones falla. La contraseña también se puede pasar en la variable CARGA_PASSWORD.
"""

import argparse
import asyncio
import os
import random
import statistics
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx

Builder = Callable[[random.Random], tuple[str, dict[str, str | int]]]

NAMES = ["Ana", "José", "María", "Luis", "Carmen", "Pedro", "Rosa", "Juan", "Elena", "Raúl"]
SURNAMES = ["Pérez", "González", "Rodríguez", "Núñez", "Batista", "Castillo", "Díaz", "Vega"]


def birth_date(rng: random.Random) -> str:
    return f"{rng.randint(1940, 2018)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * len(ordered)) - 1))
    return ordered[index]


async def login(client: httpx.AsyncClient, email: str, password: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def seed(client: httpx.AsyncClient, headers: dict[str, str], target: int) -> list[str]:
    total = (await client.get("/api/v1/patients", params={"per_page": 1}, headers=headers)).json()[
        "total"
    ]
    rng = random.Random(7)
    semaphore = asyncio.Semaphore(10)

    async def create(number: int) -> None:
        body = {
            "cedula": f"9-{number // 10000}-{number % 10000}",
            "first_name": rng.choice(NAMES),
            "last_name": f"{rng.choice(SURNAMES)} {rng.choice(SURNAMES)}",
            "birth_date": birth_date(rng),
            "sex": rng.choice(["masculino", "femenino"]),
            "phone": f"6{rng.randint(100, 999)}-{rng.randint(1000, 9999)}",
        }
        async with semaphore:
            response = await client.post("/api/v1/patients", json=body, headers=headers)
            if response.status_code not in (201, 409):
                response.raise_for_status()

    if total < target:
        print(f"Sembrando {target - total} pacientes…", file=sys.stderr)
        await asyncio.gather(*(create(total + n) for n in range(target - total)))
    ids: list[str] = []
    page = 1
    while len(ids) < 500:
        response = await client.get(
            "/api/v1/patients", params={"page": page, "per_page": 100}, headers=headers
        )
        items = response.json()["items"]
        if not items:
            break
        ids.extend(item["id"] for item in items)
        page += 1
    return ids


async def run(args: argparse.Namespace) -> int:
    password = args.password or os.environ.get("CARGA_PASSWORD", "")
    timings: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    limits = httpx.Limits(max_connections=args.usuarios * 2)
    async with httpx.AsyncClient(base_url=args.url, timeout=30, limits=limits) as client:
        headers = await login(client, args.email, password)
        patient_ids = await seed(client, headers, args.sembrar)
        if not patient_ids:
            print("No hay pacientes: use --sembrar en una base de prueba.", file=sys.stderr)
            return 2
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

        operations: list[tuple[str, int, Builder]] = [
            ("buscar paciente", 30, lambda rng: ("/api/v1/patients", {"q": rng.choice(NAMES)[:3]})),
            ("listar pacientes", 10, lambda rng: ("/api/v1/patients", {"page": rng.randint(1, 5)})),
            (
                "ficha del paciente",
                20,
                lambda rng: (f"/api/v1/patients/{rng.choice(patient_ids)}", {}),
            ),
            (
                "cuenta del paciente",
                10,
                lambda rng: (f"/api/v1/patients/{rng.choice(patient_ids)}/account", {}),
            ),
            (
                "agenda de la semana",
                20,
                lambda rng: (
                    "/api/v1/agenda/appointments",
                    {"from": today.isoformat(), "to": (today + timedelta(days=7)).isoformat()},
                ),
            ),
            ("sesión actual", 10, lambda rng: ("/api/v1/auth/me", {})),
        ]
        names = [op[0] for op in operations]
        weights = [op[1] for op in operations]
        builders: dict[str, Builder] = {op[0]: op[2] for op in operations}
        deadline = time.monotonic() + args.segundos

        async def virtual_user(seed_value: int) -> None:
            rng = random.Random(seed_value)
            while time.monotonic() < deadline:
                name = rng.choices(names, weights)[0]
                path, params = builders[name](rng)
                started = time.perf_counter()
                try:
                    response = await client.get(path, params=params, headers=headers)
                    ok = response.status_code == 200
                except httpx.HTTPError:
                    ok = False
                timings[name].append((time.perf_counter() - started) * 1000)
                if not ok:
                    errors[name] += 1
                # Una persona real piensa entre clic y clic.
                await asyncio.sleep(rng.uniform(0, args.pausa))

        await asyncio.gather(*(virtual_user(n) for n in range(args.usuarios)))

    all_times = [t for values in timings.values() for t in values]
    total = len(all_times)
    failed = sum(errors.values())
    print(
        f"{'operación':<22}{'peticiones':>11}{'p50 ms':>9}{'p95 ms':>9}{'máx ms':>9}{'errores':>9}"
    )
    for name in names:
        values = timings.get(name, [])
        if not values:
            continue
        print(
            f"{name:<22}{len(values):>11}{statistics.median(values):>9.0f}"
            f"{percentile(values, 0.95):>9.0f}{max(values):>9.0f}{errors.get(name, 0):>9}"
        )
    p95 = percentile(all_times, 0.95)
    rate = total / args.segundos
    print(
        f"{'total':<22}{total:>11}{statistics.median(all_times):>9.0f}{p95:>9.0f}"
        f"{max(all_times):>9.0f}{failed:>9}"
    )
    print(f"{args.usuarios} usuarios, {args.segundos} s, {rate:.1f} peticiones por segundo")
    if p95 > args.p95_max_ms or failed > total * 0.01:
        print("NO CUMPLE el umbral", file=sys.stderr)
        return 1
    print("Cumple el umbral")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", default=None)
    parser.add_argument("--usuarios", type=int, default=10)
    parser.add_argument("--segundos", type=int, default=60)
    parser.add_argument(
        "--pausa", type=float, default=0.5, help="pausa máxima entre peticiones (s)"
    )
    parser.add_argument("--sembrar", type=int, default=0)
    parser.add_argument("--p95-max-ms", type=float, default=500)
    raise SystemExit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()
