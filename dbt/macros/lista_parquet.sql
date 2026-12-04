{% macro lista_parquet(arquivos) -%}
  [{% for arquivo in arquivos %}'{{ arquivo | replace("'", "''") }}'{{ ", " if not loop.last }}{% endfor %}]
{%- endmacro %}
