"""Typed source records and database layout for the unified pilot."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Record):
    source_id: str
    source_type: Literal["dlc", "manufacturer"]
    filename: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    url: str | None = None
    source_date: str | None = None
    revision: str | None = None


class Product(Record):
    product_id: str
    source_type: Literal["dlc", "manufacturer"]
    manufacturer: str | None = None
    brand: str | None = None
    model: str | None = None
    family: str | None = None
    category: str | None = None
    description: str | None = None
    scope: Literal["in_scope", "uncertain", "out_of_scope"]


class Configuration(Record):
    configuration_id: str
    product_id: str
    kind: Literal["documented_setting", "fixed_sku", "partial_pair", "reported_observation"]
    validation_status: Literal["provisional", "verified"]
    scope: Literal["in_scope", "uncertain", "out_of_scope"]
    order_code: str | None = None


class Evidence(Record):
    evidence_id: str
    product_id: str
    configuration_id: str | None = None
    source_id: str
    attribute: str
    raw: str
    normalized: str | None = None
    unit: str | None = None
    qualifier: str
    locator: str
    evidence_type: Literal["reported", "tested", "documented", "option", "derived"]
    validation_status: Literal["source_observation", "provisional", "verified"]
    lower_bound: float | None = None
    upper_bound: float | None = None
    lower_inclusive: bool | None = None
    upper_inclusive: bool | None = None

    @model_validator(mode="after")
    def check_bounds(self):
        if self.lower_bound is not None and self.upper_bound is not None and self.lower_bound > self.upper_bound:
            raise ValueError("measurement bounds are inverted")
        if (self.lower_bound is None) != (self.lower_inclusive is None) or (self.upper_bound is None) != (self.upper_inclusive is None):
            raise ValueError("bound and inclusivity must be provided together")
        return self


class Option(Record):
    evidence_id: str
    product_id: str
    applicability: str | None = None


DDL = """
CREATE TABLE sources(source_id VARCHAR PRIMARY KEY, source_type VARCHAR NOT NULL, filename VARCHAR NOT NULL,
    sha256 VARCHAR NOT NULL, url VARCHAR, source_date VARCHAR, revision VARCHAR);
CREATE TABLE products(product_id VARCHAR PRIMARY KEY, source_type VARCHAR NOT NULL, manufacturer VARCHAR,
    brand VARCHAR, model VARCHAR, family VARCHAR, category VARCHAR, description VARCHAR, scope VARCHAR NOT NULL);
CREATE TABLE dlc_listings(dlc_id VARCHAR PRIMARY KEY, product_id VARCHAR UNIQUE REFERENCES products(product_id),
    consolidated_row INTEGER UNIQUE NOT NULL, raw_record JSON NOT NULL);
CREATE TABLE listing_origins(dlc_id VARCHAR REFERENCES dlc_listings(dlc_id), source_id VARCHAR REFERENCES sources(source_id),
    sheet VARCHAR NOT NULL, source_row INTEGER NOT NULL CHECK(source_row > 0), PRIMARY KEY(source_id, sheet, source_row));
CREATE TABLE configurations(configuration_id VARCHAR PRIMARY KEY, product_id VARCHAR REFERENCES products(product_id),
    kind VARCHAR NOT NULL, validation_status VARCHAR NOT NULL, scope VARCHAR NOT NULL, order_code VARCHAR);
CREATE TABLE evidence(evidence_id VARCHAR PRIMARY KEY, product_id VARCHAR REFERENCES products(product_id),
    configuration_id VARCHAR REFERENCES configurations(configuration_id), source_id VARCHAR REFERENCES sources(source_id),
    attribute VARCHAR NOT NULL, raw VARCHAR NOT NULL, normalized VARCHAR, unit VARCHAR, qualifier VARCHAR NOT NULL,
    locator VARCHAR NOT NULL, evidence_type VARCHAR NOT NULL, validation_status VARCHAR NOT NULL,
    lower_bound DOUBLE, upper_bound DOUBLE, lower_inclusive BOOLEAN, upper_inclusive BOOLEAN);
CREATE TABLE product_options(evidence_id VARCHAR PRIMARY KEY REFERENCES evidence(evidence_id),
    product_id VARCHAR REFERENCES products(product_id), applicability VARCHAR);
CREATE TABLE manufacturer_manifest(status VARCHAR NOT NULL, source_id VARCHAR REFERENCES sources(source_id), raw_record JSON NOT NULL);
CREATE TABLE extraction_issues(source_id VARCHAR REFERENCES sources(source_id), detail JSON NOT NULL);
CREATE TABLE source_links(dlc_product_id VARCHAR REFERENCES products(product_id),
    manufacturer_product_id VARCHAR REFERENCES products(product_id), configuration_id VARCHAR REFERENCES configurations(configuration_id),
    status VARCHAR NOT NULL, basis VARCHAR NOT NULL, PRIMARY KEY(dlc_product_id, manufacturer_product_id));
CREATE TABLE source_conflicts(dlc_product_id VARCHAR NOT NULL, manufacturer_product_id VARCHAR NOT NULL,
    attribute VARCHAR NOT NULL, dlc_evidence_id VARCHAR REFERENCES evidence(evidence_id),
    manufacturer_evidence_id VARCHAR REFERENCES evidence(evidence_id), status VARCHAR NOT NULL,
    FOREIGN KEY(dlc_product_id, manufacturer_product_id) REFERENCES source_links(dlc_product_id, manufacturer_product_id));
CREATE VIEW candidate_products AS SELECT * FROM products WHERE scope IN ('in_scope', 'uncertain');
CREATE VIEW candidate_configurations AS
    SELECT c.* FROM configurations c JOIN candidate_products p USING (product_id) WHERE c.scope <> 'out_of_scope';
"""
