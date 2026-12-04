{{ config(severity='error') }}

select ouvinte, artista, count(*) as linhas
from {{ ref('perfil_ouvinte_artista') }}
group by ouvinte, artista
having count(*) > 1
