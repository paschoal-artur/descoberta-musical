select ouvinte, artista, count(*) as total_escutas
from {{ ref('escutas_treino') }}
group by ouvinte, artista
