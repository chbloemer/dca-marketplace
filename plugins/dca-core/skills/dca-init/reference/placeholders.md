# Template placeholders

The templates' placeholders, their source, an example.

| Placeholder | Source | Example |
|---|---|---|
| `{{basePackage}}` / `{{basePackagePath}}` | detected | `com.acme.shop` / `com/acme/shop` |
| `{{rootNamespace}}`, `{{solutionName}}` | detected | `Acme.Shop`, `AcmeShop` |
| `{{dcaJavaVersion}}`, `{{dcaDotnetVersion}}` | looked up at init time | `0.5.0` |
| `{{junitVersion}}`, `{{testSdkVersion}}`, `{{xunitVersion}}`, `{{xunitRunnerVersion}}`, `{{targetFramework}}` | looked up / detected | `5.11.4`, `net10.0` |
| `{{layoutCalls}}` | decisions B, D | `withIncomingSubpackage("in")`, `withUseCaseSuffix("ApplicationService")` |
| `{{ruleSets}}` | decision C | `cycles,layered,hexagonal,naming` |
| `{{noLayeredModuleYet}}` | detected: no `domain`/`application`/`adapter` package below the base package | `true` / `false` |
| `{{springModulithEnabled}}` | detected | `true` / `false` |
| `{{contextName}}`, `{{description}}`, `{{packageName}}` / `{{contextNamespace}}`, `{{contextClassName}}` | detected contexts | `Shopping Cart`, `com.acme.shop.cart`, `CartContext` |
| `{{productionProjects}}`, `{{assemblyAnchors}}` | detected (.NET) | `../../src/Acme.Shop.Cart/Acme.Shop.Cart.csproj`, `Cart.CartContext` |
| `{{contextMapPath}}` | decision F | `docs/architecture/context-map.md` |
| `{{verifyCommand}}` | build system | `./gradlew test-architecture` |
| `{{build}}`, `{{guard}}`, `{{glossary}}`, `{{map}}`, `{{browserTests}}`, `{{review}}`, `{{audit}}`, `{{reviewRuleSets}}` | Phase 1 item 7 | `true`; `` `dca-modelling`, `dca-discipline`, `review-ddd`, `clean-code` `` |
| `{{catalogPath}}` | decision G (`live catalog`) | `~/…/dca-knowledge-catalog/bundle` |
