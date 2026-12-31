     1|Absolutely. I’d make documentation a permanent engineering requirement for Project APEX, not something the agents postpone until development is finished.
     2|
     3|The goal is that someone who has never seen the project should be able to clone the repository, understand the architecture, install dependencies, configure MT5, connect an account, understand the safety controls, and start operating the system without needing you to explain everything.
     4|
     5|I’d add the following section to your master prompt.
     6|
     7|13. DOCUMENTATION, PROJECT KNOWLEDGE & OPERATIONAL HANDBOOK
     8|
     9|Documentation is a permanent and mandatory part of Project APEX development.
    10|
    11|As the project evolves, ensure that the README, technical documentation, configuration guides, architecture descriptions, and operational manuals remain synchronized with the actual implementation.
    12|
    13|The documentation must describe what the system actually does, not what we intend it to do or what we hope to implement in the future.
    14|
    15|Do not allow documentation to become outdated, incomplete, misleading, or disconnected from the codebase.
    16|
    17|A. Documentation as Part of Every Development Task
    18|
    19|Every development stream, feature, architectural change, bug fix, and integration must include a documentation impact assessment.
    20|
    21|Whenever a change affects:
    22|
    23|* System architecture.
    24|* Trading strategies.
    25|* Market data acquisition.
    26|* Agent responsibilities.
    27|* Decision-making and approval workflows.
    28|* Risk management.
    29|* Order execution.
    30|* MT5 integration.
    31|* Broker connectivity.
    32|* Configuration.
    33|* Dependencies.
    34|* Installation.
    35|* Deployment.
    36|* Monitoring.
    37|* Recovery procedures.
    38|
    39|Update all affected documentation within the same development task or pull request.
    40|
    41|Do not consider a task fully complete until its necessary documentation has been updated and reviewed.
    42|
    43|B. README.md — The Project’s Main Entry Point
    44|
    45|Maintain a comprehensive, professional README.md.
    46|
    47|It must explain:
    48|
    49|1. What Project APEX is.
    50|2. Its mission and objectives.
    51|3. Core capabilities.
    52|4. Supported asset classes and instruments.
    53|5. Supported trading strategies.
    54|6. Multi-agent architecture.
    55|7. Risk management philosophy.
    56|8. Execution architecture.
    57|9. Supported brokers and MT5 integration.
    58|10. System requirements.
    59|11. Technology stack.
    60|12. Project architecture and directory structure.
    61|13. Installation instructions.
    62|14. Configuration instructions.
    63|15. Account connection procedures.
    64|16. How to start the system.
    65|17. How to stop the system safely.
    66|18. How to monitor live operations.
    67|19. How to interpret system logs and reports.
    68|20. Testing and validation procedures.
    69|21. Troubleshooting.
    70|22. Security considerations.
    71|23. Links to detailed documentation.
    72|
    73|Include a clear Quick Start section so a new operator can get started without reading the entire documentation first.
    74|
    75|C. Installation & Environment Setup
    76|
    77|Create a detailed installation and setup guide covering:
    78|
    79|* Supported operating systems.
    80|* Required software.
    81|* Python and package manager versions.
    82|* Dependencies and installation commands.
    83|* Virtual environment creation.
    84|* Environment variables.
    85|* Configuration files.
    86|* Database initialization, where applicable.
    87|* Required MT5 installation.
    88|* MT5 terminal configuration.
    89|* Network and connectivity requirements.
    90|* System health verification.
    91|* Common installation failures and solutions.
    92|
    93|Where possible, provide copyable commands and explain what each command does.
    94|
    95|Ensure instructions are tested against the actual project environment.
    96|
    97|D. MT5 Account Connection & Broker Integration Guide
    98|
    99|This is especially important.
   100|
   101|Create a comprehensive guide explaining how an operator connects a trading account to Project APEX.
   102|
   103|Document:
   104|
   105|1. Installing and configuring MetaTrader 5.
   106|2. Selecting and connecting to a supported broker.
   107|3. Logging into a demo or live trading account.
   108|4. Configuring the MT5 terminal.
   109|5. Enabling the necessary permissions.
   110|6. Configuring account connectivity within APEX.
   111|7. Setting up environment variables and credentials.
   112|8. Verifying account identity.
   113|9. Checking balance, equity, margin, and available funds.
   114|10. Verifying symbol availability and broker-specific symbol naming.
   115|11. Checking live price feeds.
   116|12. Verifying spreads and execution conditions.
   117|13. Testing order submission in a safe environment.
   118|14. Verifying stop-loss and take-profit functionality.
   119|15. Confirming position reconciliation.
   120|16. Troubleshooting connection failures.
   121|
   122|Explicitly distinguish between:
   123|
   124|* Demo accounts.
   125|* Live accounts.
   126|* Read-only monitoring.
   127|* Paper or simulated trading.
   128|* Live order execution.
   129|
   130|Never expose credentials in source code, logs, documentation examples, screenshots, or Git history.
   131|
   132|Provide safe examples using placeholders.
   133|
   134|E. Operating the Trading System
   135|
   136|Create an operator’s handbook explaining the complete operational lifecycle.
   137|
   138|A new operator must understand:
   139|
   140|Starting APEX
   141|
   142|* Environment preparation.
   143|* Configuration validation.
   144|* Database and service initialization.
   145|* MT5 connection.
   146|* Account verification.
   147|* Market data initialization.
   148|* Agent initialization.
   149|* Risk authority initialization.
   150|* System health checks.
   151|* Starting market scanning.
   152|
   153|During operation
   154|
   155|* Monitoring instruments.
   156|* Understanding trading signals.
   157|* Reviewing agent assessments.
   158|* Understanding trade approvals and rejections.
   159|* Monitoring open positions.
   160|* Reviewing account exposure.
   161|* Understanding execution logs.
   162|* Monitoring system health.
   163|* Understanding emergency shutdowns.
   164|
   165|Stopping APEX
   166|
   167|* Safely stopping new trade entries.
   168|* Managing existing positions according to the configured policy.
   169|* Closing services gracefully.
   170|* Preserving logs and state.
   171|* Verifying that no unintended processes remain active.
   172|
   173|Clearly explain what happens when the application restarts, loses connectivity, or encounters an unexpected failure.
   174|
   175|F. Architecture & Technical Documentation
   176|
   177|Maintain accurate documentation for:
   178|
   179|* Overall system architecture.
   180|* Component responsibilities.
   181|* Agent architecture and communication.
   182|* Strategy discovery and selection.
   183|* Market regime classification.
   184|* Portfolio construction.
   185|* Risk authority.
   186|* Order management.
   187|* Broker adapters.
   188|* Execution simulation.
   189|* Trade reconciliation.
   190|* Position management.
   191|* Monitoring and observability.
   192|* Data storage and persistence.
   193|* Security architecture.
   194|
   195|Include architecture diagrams, component interaction diagrams, and execution lifecycle diagrams where useful.
   196|
   197|Document actual interfaces, dependencies, data contracts, and important design decisions.
   198|
   199|G. Strategy & Research Documentation
   200|
   201|Maintain a strategy catalogue.
   202|
   203|For each strategy, document:
   204|
   205|* Strategy name.
   206|* Trading concept.
   207|* Mathematical or technical foundation.
   208|* Entry conditions.
   209|* Exit conditions.
   210|* Stop-loss logic.
   211|* Take-profit logic.
   212|* Supported instruments.
   213|* Supported timeframes.
   214|* Suitable market regimes.
   215|* Transaction cost sensitivity.
   216|* Historical performance.
   217|* Out-of-sample performance.
   218|* Known weaknesses.
   219|* Live deployment status.
   220|
   221|Clearly distinguish between experimental, research-validated, shadow-tested, simulated, and live-authorized strategies.
   222|
   223|Never describe a strategy as profitable without supporting evidence.
   224|
   225|H. Risk & Security Documentation
   226|
   227|Maintain dedicated documentation explaining:
   228|
   229|* Risk limits and their configuration.
   230|* Position sizing.
   231|* Aggregate exposure.
   232|* Correlation controls.
   233|* Drawdown protection.
   234|* Emergency shutdown.
   235|* Agent approval requirements.
   236|* Order authorization.
   237|* Credential management.
   238|* Secret storage.
   239|* Account isolation.
   240|* Audit logging.
   241|* Recovery procedures.
   242|
   243|Document exactly what safeguards prevent unauthorized or unapproved orders.
   244|
   245|I. Configuration Reference
   246|
   247|Maintain a complete configuration reference.
   248|
   249|For every important setting, explain:
   250|
   251|* Configuration key.
   252|* Purpose.
   253|* Data type.
   254|* Default value.
   255|* Allowed values.
   256|* Whether it is mandatory.
   257|* Security implications.
   258|* Whether changing it requires a restart.
   259|* Components affected.
   260|
   261|Provide separate, clearly explained configurations for research, simulation, demo, and live operation where supported.
   262|
   263|Never document an assumed default as an actual project default.
   264|
   265|J. Troubleshooting & Recovery
   266|
   267|Create a practical troubleshooting guide covering:
   268|
   269|* MT5 connection failures.
   270|* Invalid credentials.
   271|* Missing symbols.
   272|* Market data interruptions.
   273|* Abnormal spreads.
   274|* Agent failures.
   275|* Risk authority rejection.
   276|* Order submission failures.
   277|* Reconciliation mismatches.
   278|* Database errors.
   279|* Unexpected process termination.
   280|* Restart and recovery.
   281|* Logging and diagnostic procedures.
   282|
   283|For each issue, document symptoms, likely causes, diagnostic commands, safe recovery steps, and conditions requiring manual intervention.
   284|
   285|K. Documentation Quality Assurance
   286|
   287|Introduce documentation checks into the development workflow.
   288|
   289|Require:
   290|
   291|1. Broken-link checks.
   292|2. Documentation consistency checks.
   293|3. Verification of installation commands.
   294|4. Verification of configuration examples.
   295|5. Verification of directory structures and file references.
   296|6. Architecture diagram consistency.
   297|7. README accuracy.
   298|8. No committed credentials or sensitive information.
   299|
   300|Update documentation as part of the relevant PR, not in a separate future cleanup exercise.
   301|
   302|L. Required Documentation Structure
   303|
   304|Evaluate the existing repository and establish an appropriate structure. A possible organization is:
   305|
   306|docs/
   307|
   308|* architecture/
   309|* agents/
   310|* strategies/
   311|* research/
   312|* execution/
   313|* risk-management/
   314|* integrations/
   315|* mt5/
   316|* configuration/
   317|* installation/
   318|* operations/
   319|* troubleshooting/
   320|* security/
   321|* development/
   322|* decisions/
   323|
   324|Also maintain appropriate top-level documents such as:
   325|
   326|* README.md
   327|* CONTRIBUTING.md
   328|* CHANGELOG.md
   329|* SECURITY.md
   330|* LICENSE
   331|* .env.example
   332|* configuration reference
   333|* installation guide
   334|* operator handbook
   335|
   336|Do not create unnecessary duplicate documents. Reuse and improve existing documentation where appropriate.
   337|
   338|M. Documentation Ownership & Completion Gate
   339|
   340|Every development stream must identify:
   341|
   342|* Which documents are affected.
   343|* Which documents need updating.
   344|* Whether new documentation is necessary.
   345|* Whether existing instructions remain valid.
   346|
   347|Include documentation status in every development report and pull request.
   348|
   349|A feature is not considered fully delivered if its implementation is complete but its necessary documentation is missing.
   350|
   351|FINAL DOCUMENTATION PRINCIPLE
   352|
   353|Project APEX must be understandable, reproducible, maintainable, and operable by someone other than its original developer.
   354|
   355|A person should be able to:
   356|
   357|1. Discover the project.
   358|2. Understand what it does.
   359|3. Clone and install it.
   360|4. Configure its environment.
   361|5. Connect their MT5 account securely.
   362|6. Select the appropriate operating mode.
   363|7. Start the system.
   364|8. Monitor its activities.
   365|9. Understand its decisions.
   366|10. Stop it safely.
   367|11. Troubleshoot problems.
   368|12. Update and maintain it.
   369|
   370|Treat documentation as production infrastructure, not administrative overhead.
   371|
   372|One more thing I’d enforce
   373|
   374|I’d introduce a Documentation Synchronization Gate into APEX’s CI pipeline.
   375|
   376|Definition of Done — Every PR
   377|
   378|* Implementation completed and reviewed.
   379|* Tests pass.
   380|* Security and risk implications reviewed.
   381|* README updated if user-facing capabilities or setup changed.
   382|* Technical documentation updated.
   383|* Configuration examples verified.
   384|* Installation and operational instructions remain accurate.
   385|* Documentation checks pass in CI.
   386|
   387|Required before merge
   388|
   389|My recommendation: Make one document the authoritative operational handbook, and have the README serve as the entry point linking to it. Avoid having different documents independently describe the same configuration or execution process; that is how documentation becomes contradictory.
   390|
   391|Ultimately, Project APEX should not just be a trading bot that its creator knows how to operate. It should be a properly engineered, documented trading platform that another competent developer or operator can independently install, configure, understand, operate, and maintain.