
{{ config(materialized='table') }}

select distinct
    md5(rental_area) as rental_area_id,
    rental_area,
    rental_region
from {{ ref('stg_rental_data') }}
