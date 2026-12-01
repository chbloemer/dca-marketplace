# Greenfield Java build: Spring Boot 4 on Gradle

Training data knows Boot 3 builds; several of those habits fail or mislead on Boot 4. Every coordinate below was
checked against Maven Central for Boot `4.0.x` — re-check the version every time; the artifact names are stable
within the 4.x line.

## Plugins

`org.springframework.boot` is the only Gradle plugin a Boot 4 build needs. It and `io.spring.dependency-management`
resolve via `plugins { id ... version ... }` through plugin marker artifacts, published to the Gradle Plugin Portal
**and** Maven Central — either repository in `pluginManagement { repositories { ... } }` works, the default (Plugin
Portal) included. Not as `buildscript` classpath dependencies.

Prefer leaving the dependency-management plugin out and importing Boot's BOM as a Gradle platform — one plugin less,
plain Gradle dependency semantics, the BOM version follows the plugin:

```groovy
// build.gradle (Groovy DSL)
plugins {
  id 'java'
  id 'org.springframework.boot' version '{{springBootVersion}}'
}

dependencies {
  implementation platform(org.springframework.boot.gradle.plugin.SpringBootPlugin.BOM_COORDINATES)
  implementation 'org.springframework.boot:spring-boot-starter-webmvc'
  // ...
}
```

```kotlin
// build.gradle.kts (Kotlin DSL)
import org.springframework.boot.gradle.plugin.SpringBootPlugin

plugins {
  java
  id("org.springframework.boot") version "{{springBootVersion}}"
}

dependencies {
  implementation(platform(SpringBootPlugin.BOM_COORDINATES))
  implementation("org.springframework.boot:spring-boot-starter-webmvc")
  // ...
}
```

A project already using `io.spring.dependency-management` keeps it — not wrong, just not required. Never both
mechanisms.

With the platform on `implementation`, every configuration extending it inherits the managed versions. The
`test-architecture.gradle` template's `testArchitectureImplementation` does (`extendsFrom(implementation)`), so
`org.junit.jupiter:junit-jupiter` may be declared **without** `{{junitVersion}}` there; keep the explicit version only
when no Boot BOM is in play.

## Starters that Boot 4 renamed or split

| Need | Boot 3 habit | Boot 4 |
|---|---|---|
| Spring MVC | `spring-boot-starter-web` | `spring-boot-starter-webmvc` (`spring-boot-starter-web` still exists in 4.0, marked deprecated in favour of the new name) |
| `@Transactional` on use cases without a data starter | came transitively, and a manager with it | `org.springframework.boot:spring-boot-transaction` must be declared (it holds `TransactionAutoConfiguration`; `spring-tx` alone only makes the annotation compile) **and** a `PlatformTransactionManager` bean must exist — no web starter brings either. Without both, `@Transactional` is silently inert: no proxy, after-commit listeners skipped, rules green. `DCA-USE-012` demands the annotation on every publishing use case, so a greenfield project hits this before it has persistence; write a small no-op manager in the project as a visible placeholder (`dca-spring` deliberately ships none) and replace it with the data starter's. It goes into `<base>.infrastructure.config` (`dca-init`'s template `templates/java/InMemoryTransactionManagerConfiguration.java.tmpl`, which steps aside once `spring-jdbc` is present) — `DCA-LAY-004` allows manager wiring in `<base>.infrastructure..` (subpackages included) and `<base>.sharedkernel.infrastructure..` |
| Test core: JUnit 5, AssertJ, Mockito, `@SpringBootTest`, `@MockitoBean` | `spring-boot-starter-test` | `spring-boot-starter-test` — unchanged, but it no longer carries the slice annotations |
| MVC slice: `@WebMvcTest`, `@AutoConfigureMockMvc`, `MockMvc`, `MockMvcTester` | in `spring-boot-starter-test` | `spring-boot-starter-webmvc-test` |
| JDBC slice: `@JdbcTest` | in `spring-boot-starter-test` | `spring-boot-starter-jdbc-test` |
| JPA slice: `@DataJpaTest` | in `spring-boot-starter-test` | `spring-boot-starter-data-jpa-test` |

The pattern: one `spring-boot-starter-<technology>-test` per slice, on top of `spring-boot-starter-test`.

## Slice annotations moved packages

Technology-specific test annotations live under the technology's own package, not
`org.springframework.boot.test.autoconfigure.*`:

| Annotation | Boot 3 package | Boot 4 package |
|---|---|---|
| `@SpringBootTest` | `org.springframework.boot.test.context` | unchanged |
| `@WebMvcTest`, `@AutoConfigureMockMvc` | `org.springframework.boot.test.autoconfigure.web.servlet` | `org.springframework.boot.webmvc.test.autoconfigure` |
| `@JdbcTest`, `@AutoConfigureJdbc` | `org.springframework.boot.test.autoconfigure.jdbc` | `org.springframework.boot.jdbc.test.autoconfigure` |
| `@DataJpaTest` | `org.springframework.boot.test.autoconfigure.orm.jpa` | `org.springframework.boot.data.jpa.test.autoconfigure` |
| `@MockitoBean` (replaces `@MockBean`) | — | `org.springframework.test.context.bean.override.mockito` (Spring Framework) |

Slice test for a server-rendered page controller, Boot 4 imports:

```java
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(TaskPage.class)
class TaskPageTest {
  @Autowired MockMvc mockMvc;
  @MockitoBean CreateTaskInputPort createTask;
  // ...
}
```

The `@WebMvcTest` slice needs a view resolver only when a view is rendered; a controller returning a view name whose
path equals the request path fails with a circular-view-path `ServletException` — name views by content
(`task-list`), not by URL.

## Minimal greenfield `build.gradle` with DCA

```groovy
plugins {
  id 'java'
  id 'org.springframework.boot' version '{{springBootVersion}}'
}

java {
  toolchain { languageVersion = JavaLanguageVersion.of({{javaVersion}}) }
}

repositories {
  mavenCentral()
}

apply from: "gradle/plugins/test-architecture.gradle"   // written by dca-init (its templates/gradle/)
apply from: "gradle/plugins/test-e2e.gradle"            // only with pages: written by dca-add browser (e2e-testing's setup)

dependencies {
  implementation platform(org.springframework.boot.gradle.plugin.SpringBootPlugin.BOM_COORDINATES)
  implementation 'org.springframework.boot:spring-boot-starter-webmvc'
  implementation 'org.springframework.boot:spring-boot-transaction'   // + a PlatformTransactionManager @Bean in <base>.infrastructure until persistence arrives
  implementation 'dev.domaincentric:dca-building-blocks:{{dcaBuildingBlocksVersion}}'
  implementation 'dev.domaincentric:dca-spring:{{dcaSpringVersion}}'    // SpringDomainEventPublisher, SpringTransactionBoundary

  testImplementation 'org.springframework.boot:spring-boot-starter-test'
  testImplementation 'org.springframework.boot:spring-boot-starter-webmvc-test'
  testRuntimeOnly 'org.junit.platform:junit-platform-launcher'
}

tasks.withType(Test).configureEach { useJUnitPlatform() }
```

`dca-archunit` enters through the `test-architecture.gradle` template, not here. This exact build, with one bounded
context (aggregate, use case, repository port and in-memory adapter, page controller named `*Page` and
`withControllerSuffix("Page")` in the layout), runs the full catalog green and the `@WebMvcTest` slice test with it.
