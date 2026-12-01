# Transactions in an in-memory start

`dca-init` Phase 3, Java step 1. Without a data starter there is no `PlatformTransactionManager`, not even Boot's
`TransactionAutoConfiguration` (`spring-boot-transaction`); `@Transactional` is then silently inert and after-commit
listeners never fire while every rule stays green. Add:

- `org.springframework.boot:spring-boot-transaction`;
- a small `PlatformTransactionManager` bean **in the project** (a visible placeholder until a database arrives —
  `dca-spring` publishes none on purpose): `templates/java/InMemoryTransactionManagerConfiguration.java.tmpl` →
  `src/main/java/{{basePackagePath}}/infrastructure/config/InMemoryTransactionManagerConfiguration.java`;
- with Modulith, `spring-modulith-events-api` for `@ApplicationModuleListener`.

Say so in the summary. The package is not a style choice: `DCA-LAY-004` allows transaction-manager wiring in the
global infrastructure package and below it (`<base>.infrastructure..`, `infrastructure/config/` included, where the
conventions put `@Configuration` classes) and in `<base>.sharedkernel.infrastructure..` — a top-level `<base>.config`
package or a context's own package fails the rule. The template steps aside by itself once `spring-jdbc` is on the
class path (`@ConditionalOnMissingClass`), so a data starter cannot leave the placeholder in charge of real writes —
verified: with `spring-boot-starter-jdbc` Boot's `JdbcTransactionManager` is the one bean, without it the
placeholder. Delete the class then anyway.
