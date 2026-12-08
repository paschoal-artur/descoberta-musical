select ouvinte, ouvido_utc
from {{ ref('escutas_treino') }}
where len(artist_credit_mbids) <> len(list_distinct(artist_credit_mbids))
