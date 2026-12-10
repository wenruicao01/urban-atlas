
{{ config(materialized='table') }}

select distinct
    md5(
        property_type || ':' || bedrooms::text
    ) as property_type_id,

    property_type,
    bedrooms,

    property_type || ' - ' ||
    bedrooms::text || ' bedroom' as property_description

from {{ ref('stg_rental_data') }}
