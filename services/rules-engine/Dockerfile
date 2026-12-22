# syntax=docker/dockerfile:1
# Build from the repository root: docker build -f services/rules-engine/Dockerfile .
FROM eclipse-temurin:17-jdk AS build
WORKDIR /repo/services/rules-engine
COPY services/rules-engine/.mvn .mvn
COPY services/rules-engine/mvnw services/rules-engine/pom.xml ./
RUN --mount=type=cache,target=/root/.m2 sh ./mvnw -B -ntp -q dependency:go-offline
# The build copies the origin rules from data/reference into the jar.
COPY data/reference /repo/data/reference
COPY services/rules-engine/src src
RUN --mount=type=cache,target=/root/.m2 sh ./mvnw -B -ntp -q -DskipTests package \
    && java -Djarmode=tools -jar target/rules-engine.jar extract --destination /app

# The version for AWS Lambda, inside Amazon's image with the emulator. The release uploads the zip file itself.
FROM build AS lambda-build
RUN --mount=type=cache,target=/root/.m2 sh ./mvnw -B -ntp -q -DskipTests -Plambda package
WORKDIR /function
RUN jar --extract --file /repo/services/rules-engine/target/rules-engine-lambda.zip

FROM public.ecr.aws/lambda/java:21 AS lambda
COPY --from=lambda-build /function /var/task
CMD ["dev.niryatpath.rules.lambda.LambdaHandler::handleRequest"]

FROM eclipse-temurin:17-jre
RUN useradd --system --uid 10001 app
WORKDIR /app
COPY --from=build /app ./
# One training start writes an archive of the loaded classes. Later starts read it and take about half the time.
RUN java -XX:ArchiveClassesAtExit=/app/classes.jsa -Dspring.context.exit=onRefresh -jar rules-engine.jar > /dev/null
USER 10001
EXPOSE 8081
ENV JAVA_TOOL_OPTIONS="-XX:SharedArchiveFile=/app/classes.jsa -Xshare:auto -XX:MaxRAMPercentage=60 -XX:TieredStopAtLevel=1"
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD ["bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/8081 && printf 'GET /actuator/health/readiness HTTP/1.0\\r\\n\\r\\n' >&3 && grep -q UP <&3"]
ENTRYPOINT ["java", "-jar", "rules-engine.jar"]
