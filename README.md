# Infrahub modules for Ansible using Ansible Collections

[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/ambv/black)

[Infrahub](https://github.com/opsmill/infrahub) by [OpsMill](https://opsmill.com) acts as a central hub to manage the data, templates and playbooks that powers your infrastructure. At its heart, Infrahub is built on 3 fundamental pillars:

- **A Flexible Schema**: A model of the infrastructure and the relation between the objects in the model, that's easily extensible.
- **Version Control**: Natively integrated into the graph database which opens up some new capabilities like branching, diffing, and merging data directly in the database.
- **Unified Storage**: By combining a graph database and git, Infrahub stores data and code needed to manage the infrastructure.

## Support

To keep the code simple, we only officially support the two latest releases of Infrahub and don't guarantee backwards compatibility beyond that. We do try and keep these breaking changes to a minimum, but sometimes changes to Infrahub's API cause us to have to make breaking changes.

## Requirements

- The two latest Infrahub releases
- Python >=3.11, <3.15
- Python modules:
  - infrahub-sdk >= 1.24.0, <2.0
  - Ansible 2.19+
- Infrahub write-enabled token when using modules or read-only token for `lookup/inventory`

## Documentation

Please refer to the [opsmill.infrahub Ansible Collection](https://docs.infrahub.app/ansible/) documentation.

## Releasing, Versioning, and Deprecation

This collection follows [Semantic Versioning](https://semver.org/). More details on versioning can be found [in the Ansible docs](https://docs.ansible.com/ansible/latest/dev_guide/developing_collections.html#collection-versions).

Pull requests into `stable` declare their release intent with a `changes/major`,
`changes/minor`, or `changes/patch` label. The release workflow calculates the
next version from these labels and opens a release pull request after
`trigger-push-stable.yml` is dispatched. Merging that release pull request tags
and publishes the collection. See the [release guide](https://github.com/opsmill/infrahub-ansible/blob/stable/dev/guides/releasing-the-collection.md)
for the full process.

We aim to deprecate behavior before removing it when possible. Breaking changes
follow SemVer and may require a new major version.
