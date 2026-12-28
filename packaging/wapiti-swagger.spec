Name:           wapiti_swagger
Version:        0.3.1
Release:        1%{?dist}
Summary:        Python library designed to parse Swagger (OpenAPI) specifications

License:        MIT
URL:            https://github.com/wapiti-scanner/wapiti_swagger
Source0:        wapiti_swagger-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  python3-setuptools
BuildRequires:  python3-wheel

Requires:       python3-yaml >= 6.0

%description
The Wapiti Swagger Parser is a Python library designed to parse Swagger (OpenAPI) specifications and extract the necessary information to generate valid HTTP requests. It focuses on providing a clean, programmatic interface for analyzing Swagger files and creating request templates without relying on external tools for OpenAPI processing.

%prep
%autosetup -n wapiti_swagger-%{version}

%build
%pyproject_wheel

%install
rm -rf %{buildroot}
# Installer le wheel sans ses dépendances
pip3 install --no-deps --root %{buildroot} --prefix /usr %{_sourcedir}/wapiti_swagger-%{version}-py3-none-any.whl

%files
%license LICENSE
%doc README.md
%{python3_sitelib}/wapiti_swagger*

%changelog
* Mon Dec 28 2026 Nicolas Surribas <nicolas.surribas@gmail.com> - 0.3.1
- Support the lists of types of OpenAPI 3.1, such as ["string", "null"]
- Ignore the default values which are null when generating an example

* Sun Dec 27 2026 Nicolas Surribas <nicolas.surribas@gmail.com> - 0.3.0
- Support allOf, anyOf, oneOf, const and enums of numbers in the generated examples
- Add the binary_value argument to generate_request_body_from_schema, to choose the value used for the files
- Ignore the entries which are not schemas instead of raising AttributeError

* Fri Dec 18 2026 Nicolas Surribas <nicolas.surribas@gmail.com> - 0.2.1
- Bound the examples generated from a schema (depth and number of values) and resolve each YAML anchor once
- Report a file nested too deeply as invalid (ValueError) instead of raising RecursionError

* Fri Nov 20 2026 Nicolas Surribas <nicolas.surribas@gmail.com> - 0.2.0
- Split the parser in several modules, simplify resolve_schema and generate_request_body_from_schema signatures
- Follow references to reusable parameters and request bodies (OpenAPI 3.x)

* Mon Oct 06 2025 Nicolas Surribas <nicolas.surribas@gmail.com> - 0.1.9
- Initial RPM packaging

