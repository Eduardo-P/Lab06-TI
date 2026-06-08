"""
SmartCold Logistics S.A.C. — Simulación de Sensores IoT
========================================================
Publicador MQTT de temperatura, humedad y estado de puerta.
Node-RED actúa como suscriptor, aplica reglas inteligentes y muestra el dashboard.

Modos de ejecución:
  [1] Automático  — datos aleatorios cada 5 segundos (igual que antes)
  [2] Manual      — menú interactivo para controlar cada sensor antes de publicar

Requisitos:
    pip install paho-mqtt

Uso:
    python smartcold_sensores.py

Topics MQTT:
    smartcold/sensor/temperatura
    smartcold/sensor/humedad
    smartcold/sensor/puerta
"""

import paho.mqtt.client as mqtt
import json
import time
import random
import sys
import threading
from datetime import datetime

# ─────────────────────────────────────────────
# CONFIGURACIÓN DEL BROKER MQTT
# ─────────────────────────────────────────────
BROKER_HOST = "broker.hivemq.com"
BROKER_PORT = 1883
CLIENTE_ID  = "smartcold-simulador-01"
INTERVALO   = 5   # segundos entre publicaciones en modo automático

TOPIC_TEMP    = "smartcold/sensor/temperatura"
TOPIC_HUMEDAD = "smartcold/sensor/humedad"
TOPIC_PUERTA  = "smartcold/sensor/puerta"

# ─────────────────────────────────────────────
# PARÁMETROS DE SIMULACIÓN (modo automático)
# ─────────────────────────────────────────────
TEMP_NORMAL_MIN  = 2.0
TEMP_NORMAL_MAX  = 8.0
HUMEDAD_MIN      = 30.0   # %  — límite inferior (alerta si < 30)
HUMEDAD_MAX      = 70.0   # %  — límite superior (alerta si > 70)
PROB_ALERTA_TEMP = 0.15
PROB_PUERTA_OPEN = 0.10

# ─────────────────────────────────────────────
# ESTADO COMPARTIDO
# ─────────────────────────────────────────────
estado = {
    "puerta_abierta":        False,
    "tiempo_puerta_abierta": 0.0,
    "ultimo_cambio_puerta":  None,
}


# ─────────────────────────────────────────────
# CALLBACKS MQTT
# ─────────────────────────────────────────────
def on_connect(client, userdata, flags, rc):
    codigos = {0: "Conexión exitosa", 1: "Versión de protocolo incorrecta",
               2: "Identificador inválido", 3: "Servidor no disponible",
               4: "Usuario o contraseña incorrectos", 5: "No autorizado"}
    msg = codigos.get(rc, f"Código desconocido: {rc}")
    print(f"[MQTT] {'✔' if rc == 0 else '✘'} {msg} → {BROKER_HOST}:{BROKER_PORT}")


def on_disconnect(client, userdata, rc):
    if rc != 0:
        print(f"[MQTT] Desconexión inesperada (rc={rc}). Reconectando...")


# ─────────────────────────────────────────────
# GENERADORES DE DATOS — MODO AUTOMÁTICO
# ─────────────────────────────────────────────
def simular_temperatura() -> dict:
    if random.random() < PROB_ALERTA_TEMP:
        temp = round(random.uniform(8.1, 12.0) if random.random() < 0.5
                     else random.uniform(-2.0, 1.9), 2)
        estado_temp = "ALERTA"
    else:
        temp = round(random.uniform(TEMP_NORMAL_MIN, TEMP_NORMAL_MAX), 2)
        estado_temp = "NORMAL"

    return {
        "sensor_id": "TMP-001", "tipo": "temperatura",
        "valor": temp, "unidad": "°C", "estado": estado_temp,
        "rango_min": TEMP_NORMAL_MIN, "rango_max": TEMP_NORMAL_MAX,
        "timestamp": datetime.now().isoformat(),
    }


def simular_humedad() -> dict:
    # Genera valores dentro del rango normal (30–70 %)
    humedad = round(random.uniform(HUMEDAD_MIN, HUMEDAD_MAX), 2)
    return {
        "sensor_id": "HUM-001", "tipo": "humedad",
        "valor": humedad, "unidad": "%", "estado": "NORMAL",
        "rango_min": HUMEDAD_MIN, "rango_max": HUMEDAD_MAX,
        "timestamp": datetime.now().isoformat(),
    }


def simular_puerta() -> dict:
    if random.random() < PROB_PUERTA_OPEN and not estado["puerta_abierta"]:
        estado["puerta_abierta"] = True
        estado["tiempo_puerta_abierta"] = 0.0
    elif estado["puerta_abierta"]:
        if random.random() < 0.30:
            estado["puerta_abierta"] = False
            estado["tiempo_puerta_abierta"] = 0.0
        else:
            estado["tiempo_puerta_abierta"] += INTERVALO

    tiempo = estado["tiempo_puerta_abierta"] if estado["puerta_abierta"] else 0.0
    estado_puerta = "ALERTA" if tiempo > 15 else ("ABIERTA" if estado["puerta_abierta"] else "CERRADA")

    return {
        "sensor_id": "PRT-001", "tipo": "puerta",
        "valor": "abierta" if estado["puerta_abierta"] else "cerrada",
        "tiempo_abierta_seg": round(tiempo, 1),
        "estado": estado_puerta,
        "timestamp": datetime.now().isoformat(),
    }


# ─────────────────────────────────────────────
# GENERADORES DE DATOS — MODO MANUAL
# ─────────────────────────────────────────────
def _leer_float(prompt: str, minval: float, maxval: float, default: float) -> float:
    """Lee un float del usuario con validación de rango."""
    while True:
        try:
            raw = input(f"  {prompt} [{minval}–{maxval}] (Enter = {default}): ").strip()
            if raw == "":
                return default
            val = float(raw)
            if minval <= val <= maxval:
                return val
            print(f"  ⚠ Valor fuera de rango ({minval}–{maxval}). Intenta de nuevo.")
        except ValueError:
            print("  ⚠ Ingresa un número válido.")


def _leer_opcion(prompt: str, opciones: dict, default: str) -> str:
    """Lee una opción de un menú simple."""
    opciones_str = " / ".join(f"[{k}] {v}" for k, v in opciones.items())
    while True:
        raw = input(f"  {prompt} {opciones_str} (Enter = {default}): ").strip().upper()
        if raw == "":
            return default
        if raw in opciones:
            return raw
        print(f"  ⚠ Opción inválida. Elige entre: {list(opciones.keys())}")


def manual_temperatura() -> dict:
    print("\n  ── Sensor TEMPERATURA ──")
    temp = _leer_float("Temperatura (°C)", -5.0, 15.0, 5.0)
    estado_temp = "ALERTA" if (temp > TEMP_NORMAL_MAX or temp < TEMP_NORMAL_MIN) else "NORMAL"
    print(f"  → Estado calculado: {estado_temp}")
    return {
        "sensor_id": "TMP-001", "tipo": "temperatura",
        "valor": round(temp, 2), "unidad": "°C", "estado": estado_temp,
        "rango_min": TEMP_NORMAL_MIN, "rango_max": TEMP_NORMAL_MAX,
        "timestamp": datetime.now().isoformat(),
    }


def manual_humedad() -> dict:
    print("\n  ── Sensor HUMEDAD ──")
    hum = _leer_float("Humedad relativa (%)", 0.0, 100.0, 55.0)
    estado_hum = "ALERTA" if (hum > HUMEDAD_MAX or hum < HUMEDAD_MIN) else "NORMAL"
    print(f"  → Estado calculado: {estado_hum}")
    return {
        "sensor_id": "HUM-001", "tipo": "humedad",
        "valor": round(hum, 2), "unidad": "%", "estado": estado_hum,
        "rango_min": HUMEDAD_MIN, "rango_max": HUMEDAD_MAX,
        "timestamp": datetime.now().isoformat(),
    }


def manual_puerta() -> dict:
    print("\n  ── Sensor PUERTA ──")
    opcion = _leer_opcion("Estado de puerta:", {"A": "Abierta", "C": "Cerrada"}, "C")
    abierta = (opcion == "A")

    tiempo = 0.0
    if abierta:
        tiempo = _leer_float("Tiempo abierta (segundos)", 0.0, 120.0, 0.0)

    estado_puerta = "ALERTA" if tiempo > 15 else ("ABIERTA" if abierta else "CERRADA")
    print(f"  → Estado calculado: {estado_puerta}")
    return {
        "sensor_id": "PRT-001", "tipo": "puerta",
        "valor": "abierta" if abierta else "cerrada",
        "tiempo_abierta_seg": round(tiempo, 1),
        "estado": estado_puerta,
        "timestamp": datetime.now().isoformat(),
    }


# ─────────────────────────────────────────────
# PUBLICACIÓN MQTT
# ─────────────────────────────────────────────
def publicar(client: mqtt.Client, topic: str, payload: dict):
    mensaje = json.dumps(payload, ensure_ascii=False)
    client.publish(topic, mensaje, qos=1)

    estado_val = payload.get("estado", "")
    icono = "🔴 ALERTA" if estado_val == "ALERTA" else ("🟡" if estado_val == "ABIERTA" else "🟢")
    print(
        f"  [{icono}] {topic.split('/')[-1].upper():12s}"
        f" → valor: {str(payload.get('valor', '')):<10}"
        f" estado: {estado_val}"
    )


# ─────────────────────────────────────────────
# MODO AUTOMÁTICO
# ─────────────────────────────────────────────
def modo_automatico(client: mqtt.Client):
    print(f"\n  Intervalo de publicación: {INTERVALO} segundos")
    print("  Presiona Ctrl+C para detener.\n")

    ciclo = 1
    try:
        while True:
            print(f"--- Ciclo #{ciclo} | {datetime.now().strftime('%H:%M:%S')} ---")
            datos = [simular_temperatura(), simular_humedad(), simular_puerta()]
            topics = [TOPIC_TEMP, TOPIC_HUMEDAD, TOPIC_PUERTA]
            for t, d in zip(topics, datos):
                publicar(client, t, d)

            alertas = [d for d in datos if d.get("estado") == "ALERTA"]
            if alertas:
                print(f"\n  ⚠️  {len(alertas)} ALERTA(S) ACTIVA(S)\n")

            ciclo += 1
            time.sleep(INTERVALO)
    except KeyboardInterrupt:
        print("\n[INFO] Modo automático detenido.")


# ─────────────────────────────────────────────
# MODO MANUAL
# ─────────────────────────────────────────────
def modo_manual(client: mqtt.Client):
    print("\n  Modo manual activado.")
    print("  En cada ciclo podrás ingresar los valores de cada sensor.")
    print("  Presiona Ctrl+C para salir.\n")

    ciclo = 1
    try:
        while True:
            print(f"\n{'='*50}")
            print(f"  CICLO #{ciclo} | {datetime.now().strftime('%H:%M:%S')}")
            print(f"{'='*50}")

            # Submenú: ¿configurar todos o solo algunos?
            print("\n  ¿Qué sensores deseas configurar?")
            print("  [1] Todos (temperatura + humedad + puerta)")
            print("  [2] Solo temperatura")
            print("  [3] Solo humedad")
            print("  [4] Solo puerta")
            print("  [5] Usar valores aleatorios este ciclo")
            print("  [0] Salir")

            opcion = input("\n  Opción: ").strip()

            if opcion == "0":
                break
            elif opcion == "1":
                datos_temp    = manual_temperatura()
                datos_humedad = manual_humedad()
                datos_puerta  = manual_puerta()
            elif opcion == "2":
                datos_temp    = manual_temperatura()
                datos_humedad = simular_humedad()
                datos_puerta  = simular_puerta()
            elif opcion == "3":
                datos_temp    = simular_temperatura()
                datos_humedad = manual_humedad()
                datos_puerta  = simular_puerta()
            elif opcion == "4":
                datos_temp    = simular_temperatura()
                datos_humedad = simular_humedad()
                datos_puerta  = manual_puerta()
            elif opcion == "5":
                datos_temp    = simular_temperatura()
                datos_humedad = simular_humedad()
                datos_puerta  = simular_puerta()
            else:
                print("  ⚠ Opción inválida.")
                continue

            print(f"\n--- Publicando ciclo #{ciclo} ---")
            publicar(client, TOPIC_TEMP,    datos_temp)
            publicar(client, TOPIC_HUMEDAD, datos_humedad)
            publicar(client, TOPIC_PUERTA,  datos_puerta)

            alertas = [d for d in [datos_temp, datos_humedad, datos_puerta]
                       if d.get("estado") == "ALERTA"]
            if alertas:
                print(f"\n  ⚠️  {len(alertas)} ALERTA(S) ACTIVA(S)")

            ciclo += 1

            cont = input("\n  Presiona Enter para continuar (o escribe 'salir'): ").strip().lower()
            if cont == "salir":
                break

    except KeyboardInterrupt:
        print("\n[INFO] Modo manual detenido.")


# ─────────────────────────────────────────────
# MENÚ PRINCIPAL
# ─────────────────────────────────────────────
def seleccionar_modo() -> str:
    print("\n" + "="*60)
    print("  SmartCold Logistics S.A.C. — Simulador de Sensores IoT")
    print("="*60)
    print(f"  Broker  : {BROKER_HOST}:{BROKER_PORT}")
    print(f"  Topics  : {TOPIC_TEMP}")
    print(f"            {TOPIC_HUMEDAD}")
    print(f"            {TOPIC_PUERTA}")
    print("="*60)
    print("\n  Selecciona el modo de ejecución:")
    print("  [1] Automático  — datos aleatorios cada 5 segundos")
    print("  [2] Manual      — ingresas los valores en tiempo real")
    print()

    while True:
        opcion = input("  Modo: ").strip()
        if opcion in ("1", "2"):
            return opcion
        print("  ⚠ Ingresa 1 o 2.")


def main():
    modo = seleccionar_modo()

    client = mqtt.Client(client_id=CLIENTE_ID, protocol=mqtt.MQTTv311)
    client.on_connect    = on_connect
    client.on_disconnect = on_disconnect

    try:
        client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
    except Exception as e:
        print(f"[ERROR] No se pudo conectar al broker: {e}")
        return

    client.loop_start()
    time.sleep(1.5)  # Esperar confirmación de conexión

    if modo == "1":
        modo_automatico(client)
    else:
        modo_manual(client)

    client.loop_stop()
    client.disconnect()
    print("[MQTT] Desconectado del broker. Fin del programa.")


if __name__ == "__main__":
    main()
