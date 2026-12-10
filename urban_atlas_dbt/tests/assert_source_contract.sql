-- Every source area must have six layouts and the same 20 reporting quarters.
with expected_layouts(property_type, bedrooms) as (
    values ('flat', 1), ('flat', 2), ('flat', 3),
           ('house', 2), ('house', 3), ('house', 4)
),
source_data as (
    select * from {{ source('raw_rental', 'stg_rent_v2') }}
),
quarters as (
    select distinct quarter from source_data
),
areas as (
    select distinct rental_area from source_data
),
expected_grain as (
    select a.rental_area, l.property_type, l.bedrooms, q.quarter
    from areas a
    cross join expected_layouts l
    cross join quarters q
),
actual_grain as (
    select rental_area, property_type, bedrooms, quarter
    from source_data
),
violations as (
    select 'missing_or_extra_grain' as issue
    from (
        (select * from expected_grain except select * from actual_grain)
        union all
        (select * from actual_grain except select * from expected_grain)
    ) mismatches

    union all

    select 'duplicate_grain' as issue
    from source_data
    group by rental_area, property_type, bedrooms, quarter
    having count(*) <> 1

    union all

    select 'invalid_value_or_label' as issue
    from source_data
    where lower(btrim(rental_area)) = 'group total'
       or btrim(rental_area) = ''
       or btrim(rental_region) = ''
       or lease_count < 0
       or median_rent < 0
       or extract(day from quarter) <> 1
       or extract(month from quarter) not in (3, 6, 9, 12)

    union all

    select 'region_mapping_changed' as issue
    from source_data
    group by rental_area
    having count(distinct rental_region) <> 1

    union all

    select 'quarter_window' as issue
    from quarters
    having count(*) <> 20
       or (extract(year from max(quarter)) * 4
           + extract(quarter from max(quarter)))
        - (extract(year from min(quarter)) * 4
           + extract(quarter from min(quarter))) <> 19
)
select * from violations
