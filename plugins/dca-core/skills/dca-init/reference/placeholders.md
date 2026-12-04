# Template placeholders

| Placeholder | Source | Example |
|---|---|---|
| `{{basePackage}}` / `{{basePackagePath}}` | detected | `com.acme.shop` / `com/acme/shop` |
| `{{rootNamespace}}`, `{{solutionName}}` | detected | `Acme.Shop`, `AcmeShop` |
| `{{dcaJavaVersion}}`, `{{dcaDotnetVersion}}` | looked up at init time | `0.5.0` |
| `{{dcaBuildingBlocksVersion}}`, `{{dcaSpringVersion}}`, `{{dcaModulithVersion}}` | looked up at init time, each on its own (Java) | `0.2.0` |
| `{{junitVersion}}`, `{{testSdkVersion}}`, `{{xunitVersion}}`, `{{xunitRunnerVersion}}`, `{{targetFramework}}` | looked up / detected | `5.11.4`, `net10.0` |
| `{{layoutCalls}}` | decisions B, D | `withIncomingSubpackage("in")`, `withUseCaseSuffix("ApplicationService")` |
| `{{ruleSets}}` | decision C | `cycles,layered,hexagonal,naming` |
| `{{noLayeredModuleYet}}` | detected: no `domain`/`application`/`adapter` package below the base package | `true` / `false` |
| `{{springModulithEnabled}}` | detected | `true` / `false` |
| `{{contextName}}`, `{{description}}`, `{{packageName}}` / `{{contextNamespace}}`, `{{contextClassName}}` | detected contexts | `Shopping Cart`, `com.acme.shop.cart`, `CartContext` |
| `{{sharedKernelNamespace}}` | detected shared kernel (.NET) | `Acme.Shop.SharedKernel` |
| `{{productionProjects}}`, `{{assemblyAnchors}}` | detected (.NET) | `../../src/Acme.Shop.Cart/Acme.Shop.Cart.csproj`, `Cart.CartContext` |
| `{{contextMapPath}}` | decision F | `docs/architecture/context-map.md` |
| `{{verifyCommand}}` | build system, `rule:dca-init/build-command` | `./gradlew test-architecture` |
| `{{build}}`, `{{guard}}`, `{{glossary}}`, `{{map}}`, `{{browserTests}}`, `{{review}}`, `{{audit}}`, `{{reviewRuleSets}}` | Phase 1 item 7 | `true`; `` `dca-modelling`, `dca-discipline`, `review-ddd`, `clean-code` `` |
| `{{catalogPath}}` | decision G (`live catalog`) | `~/…/dca-knowledge-catalog/bundle` |
| `{{catalogPathLine}}` | decision G: `catalog_path: {{catalogPath}}` with a live catalog, else empty | `catalog_path: ~/…/bundle` |
| `{{language}}`, `{{basePackageOrNamespace}}`, `{{frameworkPreset}}`, `{{frameworkOrigin}}`, `{{injectableFqn}}`, `{{transactionalFqn}}`, `{{transactionMode}}`, `{{operationContainers}}` | the resolved preset report | `java`, `com.acme.shop`, `spring`, `detected`, `org.springframework.stereotype.Service`, `…Transactional`, `declarative`, (empty) |
| `{{useCaseSuffix}}`, `{{inputPortSuffix}}`, `{{repositorySuffix}}`, `{{controllerSuffix}}`, `{{restControllerSuffix}}` | decision D, or the existing `DcaLayout` | `UseCase`, `InputPort`, `Repository`, `Controller`, `Resource` |
| `{{rulesSarif}}` | build system — where the rule suite writes its run as SARIF: Gradle `build/dca/rules.sarif`, Maven `target/dca/rules.sarif` (both relative to the module holding the architecture test), .NET `tests/{{solutionName}}.ArchitectureTests/TestResults/dca/rules.sarif` | `build/dca/rules.sarif` |
| `{{failureSuffix}}` | decision D (INIT-FAILURE-SUFFIX, or the existing failures; default `Exception`) | `Exception` / `none` |
