# An integration level

Two shapes. **Port test**: a use case through its input port in the wired application — real outgoing adapters,
persistence as the project runs it in tests, external systems stubbed at the protocol (`http-stub`); the use case
tested once, however many adapters call it. **Adapter test**: one incoming adapter against a stubbed input port —
the command it makes of the request, the page or response it makes of the result and each refusal.

Own source set or test project, own command (unit runs stay fast; a check tells the command from the test's
path). Versions looked up (Maven Central, NuGet).

## Java — Gradle

A source set beside `src/test` and its own task — in `build.gradle`, or where the project keeps its other test
levels (a `gradle/plugins/test-e2e.gradle` applied from `build.gradle`: then a `test-integration.gradle` beside it,
same style):

```groovy
sourceSets {
  testIntegration {
    java.srcDir file('src/test-integration/java')
    resources.srcDir file('src/test-integration/resources')
    compileClasspath += sourceSets.main.output
    runtimeClasspath += sourceSets.main.output
  }
}

configurations {
  testIntegrationImplementation.extendsFrom(testImplementation)
  testIntegrationRuntimeOnly.extendsFrom(testRuntimeOnly)
}

tasks.register('test-integration', Test) {
  description = 'Runs the integration tests from src/test-integration.'
  group = 'verification'
  testClassesDirs = sourceSets.testIntegration.output.classesDirs
  classpath = sourceSets.testIntegration.runtimeClasspath
  useJUnitPlatform()
}

tasks.named('check') { dependsOn 'test-integration' }
```

`extendsFrom(testImplementation)` gives the source set the unit tests' dependencies, test slices included. A
slice only the integration level needs goes into `testIntegrationImplementation` — with Spring Boot 4 the starter
per slice (`spring-boot-starter-webmvc-test` for a web application), not the old catch-all
`spring-boot-starter-test`; ids from the generator's metadata or the build `dca-new` wrote.

Command `./gradlew test-integration`; compile `./gradlew testIntegrationClasses`.

## Java — Maven

The same directory, added as a test source by `build-helper-maven-plugin`:

```xml
<plugin>
  <groupId>org.codehaus.mojo</groupId>
  <artifactId>build-helper-maven-plugin</artifactId>
  <executions>
    <execution>
      <id>add-integration-tests</id>
      <phase>generate-test-sources</phase>
      <goals><goal>add-test-source</goal></goals>
      <configuration>
        <sources><source>src/test-integration/java</source></sources>
      </configuration>
    </execution>
  </executions>
</plugin>
```

Surefire then runs both directories: command `./mvnw test`, a single test still selected with
`-Dtest=<Class>#<method>`. A Failsafe run of its own selects with `-Dit.test` instead — a project that wants one
says so in its profile, with the flag.

## The smoke test (Java)

One test that starts the wired application:

```java
@SpringBootTest
class ApplicationIntegrationTest {

  @Autowired ApplicationContext context;

  @Test
  void theApplicationStarts() {
    assertThat(context.getBeanDefinitionCount()).isPositive();
  }
}
```

Shown to fail once: create `src/test-integration/resources/application.yml` with the line
`spring.main.sources: does.not.Exist`, run the command — red, the context cannot start — delete the file, green.
`.yml` even where the application keeps `application.properties`: a test `application.properties` would replace
the main one, a `.yml` is read beside it.

The generator's `@SpringBootTest` context test in the unit source set stays: on a fresh skeleton it is the unit
suite's only test, and a unit command that runs none fails a check that requires it.

## Starting clean — the project's reset convention (Java)

Integration tests share one application context and one test database, so each test starts by emptying what it
writes — a `@BeforeEach` deleting the rows, in the test class or a small base class the level's tests extend:

```java
@SpringBootTest
@AutoConfigureMockMvc
abstract class IntegrationTest {

  @Autowired JdbcClient jdbcClient;   // or the JPA repositories' deleteAll()

  @BeforeEach
  void startClean() {
    jdbcClient.sql("DELETE FROM <table>").update();   // one line per table the tests write
  }
}
```

**Not** `@DirtiesContext` per test method (rebuilds the context per test), not a random schema per test. Write
the convention into the skeleton with the smoke test, even before there is a table — a test stage follows the
layout it finds.

## The two shapes (Java, Spring)

Port test: the input port from the wired application; assert on what the use case returns and what persistence
holds — no request, no page:

```java
class AddTaskIntegrationTest extends IntegrationTest {

  @Autowired AddTaskInputPort addTask;

  @Test
  void aTrimmedTitleIsStored() {
    addTask.execute(new AddTaskCommand("  Milch kaufen "));
    assertThat(jdbcClient.sql("SELECT title FROM tasks").query(String.class).single()).isEqualTo("Milch kaufen");
  }
}
```

Adapter test: the controller in the web slice, input port stubbed; assert what only the page shows — the
result's and each refusal's translation:

```java
@WebMvcTest(TaskController.class)
class TaskControllerIntegrationTest {

  @Autowired MockMvc mvc;
  @MockitoBean AddTaskInputPort addTask;

  @Test
  void aRefusedTitleShowsTheMessageAndKeepsTheInput() throws Exception {
    when(addTask.execute(any())).thenThrow(new TitleLengthViolated(201));
    mvc.perform(post("/tasks").param("title", "x".repeat(201)))
        .andExpect(status().isOk())
        .andExpect(content().string(containsString("höchstens 200 Zeichen")));
  }
}
```

The `IntegrationTest` base class above is the port tests' (the wired application, the reset); an adapter test
starts only its slice and needs no reset — it writes nothing.

## .NET

Own test project `<Solution>.IntegrationTests`, hosting the application in memory:

```bash
dotnet new xunit -n <Name>.IntegrationTests -o tests/<Name>.IntegrationTests
dotnet sln add tests/<Name>.IntegrationTests
dotnet add tests/<Name>.IntegrationTests reference src/<Name>.Web
dotnet add tests/<Name>.IntegrationTests package Microsoft.AspNetCore.Mvc.Testing
```

`WebApplicationFactory<Program>` needs the host's `Program` visible: `public partial class Program;` at the end
of `Program.cs`. The smoke test:

```csharp
public class ApplicationTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    [Fact]
    public async Task TheApplicationStarts()
    {
        var response = await factory.CreateClient().GetAsync("/");
        response.EnsureSuccessStatusCode();
    }
}
```

Shown to fail once: change `"/"` to a path the application does not serve, run
`dotnet test tests/<Name>.IntegrationTests`: red; restore: green. No page at `/` → ask for an endpoint it has.

**The two shapes (.NET):** the port test resolves the input port from the factory's services
(`factory.Services.CreateScope().ServiceProvider.GetRequiredService<IAddTask>()`) and asserts on its result and
the store; the adapter test replaces the port in the host (`factory.WithWebHostBuilder(b =>
b.ConfigureTestServices(s => s.AddSingleton<IAddTask>(stub)))`) and asserts on the response's status and body.

**Starting clean (.NET):** one `WebApplicationFactory<Program>` per class (`IClassFixture`), and a reset of what
the tests write before each test — a `DELETE` through the host's connection, or the in-memory store's `Clear()`
resolved from the factory's services — in the test's constructor or a shared base class. Not a new factory per
test method: the same context rebuild the Java note warns about.

## Recorded

Three lines in `dca.profile.yaml` at the project root — source set, command, reset convention:
`integration: src/test-integration`, `integrationTest: ./gradlew test-integration` (Maven: `./mvnw test`; .NET:
`integration: tests/<Name>.IntegrationTests`, `integrationTest: dotnet test tests/<Name>.IntegrationTests`) and
`reset: each test empties the tables it writes in @BeforeEach (IntegrationTest base class); never a context per
test`. A delivery pipeline's setup detects the task, the added test source or the project and proposes its
`test.integration:` line.
