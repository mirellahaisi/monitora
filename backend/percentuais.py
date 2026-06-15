def calcular_percentual(parte, total, casas=1):
    total = int(total or 0)
    parte = int(parte or 0)

    if total <= 0:
        return 0

    percentual = round((parte / total) * 100, casas)
    return int(percentual) if percentual == int(percentual) else percentual


def formatar_percentual(valor):
    numero = float(valor or 0)
    if numero == int(numero):
        return str(int(numero))
    return f"{numero:.1f}".rstrip("0").rstrip(".")
