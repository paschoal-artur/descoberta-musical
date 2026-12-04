select
    date '{{ var("dia_coleta") }}' as dia,
    count(*) as escutas,
    min(ouvido_utc) as primeira_escuta,
    max(ouvido_utc) as ultima_escuta
from read_parquet({{ lista_parquet(var("arquivos_dia")) }})
