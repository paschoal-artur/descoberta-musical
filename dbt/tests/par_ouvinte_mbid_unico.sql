{{ config(severity='error') }}

select ouvinte, artista, count(*) as linhas
from {{ ref('perfil_ouvinte_mbid') }}
group by ouvinte, artista
having count(*) > 1
   or min(total_escutas) <= 0
   or try_cast(artista as uuid) is null
   or try_cast(artista as uuid) = '00000000-0000-0000-0000-000000000000'::uuid
