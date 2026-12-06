{{ config(severity='error') }}

select *
from {{ ref('resumo_diario') }}
where escutas <> {{ var('escutas_no_manifesto') }}
   or escutas <= 0
   or primeira_escuta is null
   or ultima_escuta is null
   or cast(primeira_escuta as date) <> dia
   or cast(ultima_escuta as date) <> dia
