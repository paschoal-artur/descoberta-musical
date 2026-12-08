select ouvinte, artista, count(*) as total_escutas
from {{ ref('escutas_treino') }}
where nullif(artista, '') is not null
group by ouvinte, artista
