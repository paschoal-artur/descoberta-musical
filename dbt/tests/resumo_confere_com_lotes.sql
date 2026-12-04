{{ config(severity='error') }}

select *
from {{ ref('resumo_diario') }}
where escutas <> {{ var('escutas_no_manifesto') }}
   or cast(primeira_escuta as date) <> dia
   or cast(ultima_escuta as date) <> dia
